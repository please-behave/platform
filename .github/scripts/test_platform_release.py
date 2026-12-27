import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import cast, override
from unittest import mock

import platform_release
from platform_release import EDGE, OLDEST_POSTGRES, Manifest, Plan, Platform
from versions import COMPONENTS, REGISTRY, RefusedError

SETTINGS = "PASSWORD: ${PASSWORD:?}"


def digest(component: str, version: str) -> str:
    return "sha256:" + f"{component}-{version}".encode().hex().ljust(64, "0")[:64]


class World:
    """GitHub and the registry, as far as a release touches them. `broken` names the call that fails, once."""

    def __init__(self) -> None:
        self.newest: dict[str, str] = dict.fromkeys(COMPONENTS, "1.0.0")
        self.tags: dict[str, str] = {}
        self.releases: list[dict[str, object]] = []
        self.files: dict[str, dict[str, str]] = {}
        self.contracting: dict[str, str] = {}
        self.broken: str | None = None

    def execute(self, command: list[str]) -> str:
        line = " ".join(command)
        if self.broken and self.broken in line:
            self.broken = None
            raise subprocess.CalledProcessError(1, command, stderr="broken")
        if command[:4] == ["docker", "buildx", "imagetools", "inspect"]:
            return self.inspect(command)
        if command[:4] == ["docker", "buildx", "imagetools", "create"]:
            self.tags[command[5]] = command[6].partition("@")[2]
            return ""
        if command[:2] == ["gh", "api"]:
            return self.api(command)
        return self.release(command)

    def inspect(self, command: list[str]) -> str:
        name = command[4]
        component, _, version = name.removeprefix(f"{REGISTRY}/").partition(":v")
        found = self.tags.get(name) or (digest(component, version) if version else None)
        if found is None:
            raise subprocess.CalledProcessError(1, command, stderr=f"ERROR: {name}: not found")
        return found

    def api(self, command: list[str]) -> str:
        path = command[-1] if "contents" in command[-1] else command[2]
        if "contracting.txt" in path:
            return self.contracting.get(path.rpartition("=v")[2], "# comment")
        if path.endswith("releases/latest"):
            return "v" + self.newest[path.split("/")[2]]
        return json.dumps([self.releases])

    def release(self, command: list[str]) -> str:
        action, name = command[2], command[3]
        if action == "download":
            return self.files[name]["platform.json"]
        if action == "create":
            self.files[name] = {Path(path).name: Path(path).read_text(encoding="utf-8") for path in command[4:6]}
            assets = [{"name": file} for file in self.files[name]]
            self.releases.append({"tag_name": name, "draft": True, "prerelease": False, "assets": assets})
        else:
            next(release for release in self.releases if release["tag_name"] == name)["draft"] = False
        return ""


class ReleaseTest(unittest.TestCase):
    root: Path = Path()
    world: World = World()

    @property
    def platform(self) -> Platform:
        return Platform("please-behave/platform", self.world.execute, lambda _: None, self.root)

    @override
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.write("state/cli.json", '{"minimum": "4.9.0", "tested": "4.9.0", "limits": []}')
        self.write("state/blocked.json", "[]")
        self.write(OLDEST_POSTGRES, "image: docker.io/library/postgres:17-alpine")
        self.edge()
        self.world = World()
        pause = mock.patch("time.sleep")
        _ = pause.start()
        self.addCleanup(pause.stop)

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        _ = path.write_text(text, encoding="utf-8")

    def edge(self, settings: str = SETTINGS, postgres: str = "19") -> None:
        images = "\n".join(f"image: {REGISTRY}/{name}:v0.1.0@{digest(name, '0.1.0')}" for name in COMPONENTS)
        self.write(EDGE, f"# Edge\n{settings}\nimage: docker.io/library/postgres:{postgres}-alpine\n{images}\n")

    def plan(self, named: str = "", at_least: str = "") -> Plan:
        plan = self.platform.prepare(named, at_least)
        if plan is None:
            self.fail("There is nothing to release")
        return plan

    def ship(self, **versions: str) -> str:
        self.world.newest |= {name.replace("_", "-"): version for name, version in versions.items()}
        plan = self.plan()
        self.platform.publish(plan, dry_run=False)
        return plan["manifest"]["version"]

    # @verifies REQ-0001: files of a version, tags of all four images with the content of the component releases
    def test_the_first_version_is_complete(self) -> None:
        self.assertEqual(self.ship(ledger="4.2.0"), "1.0.0")
        self.assertEqual(self.world.tags[f"{REGISTRY}/ledger:1.0.0-platform"], digest("ledger", "4.2.0"))
        self.assertEqual(len(self.world.tags), len(COMPONENTS))
        manifest = cast("Manifest", json.loads(self.world.files["v1.0.0"]["platform.json"]))
        self.assertEqual(manifest["settings"], ["PASSWORD"])
        self.assertEqual(manifest["postgres"], {"minimum": 17, "example": 19})
        compose = self.world.files["v1.0.0"]["compose.yaml"]
        self.assertIn(f"image: {REGISTRY}/ledger:1.0.0-platform@{digest('ledger', '4.2.0')}\n", compose)
        self.assertNotIn(":v", compose)
        self.assertFalse(self.world.releases[0]["draft"])

    # @verifies REQ-0004: the highest jump of a component decides, and nothing happens without a change
    def test_the_highest_jump_decides(self) -> None:
        _ = self.ship()
        self.assertIsNone(self.platform.prepare("", ""))
        self.assertEqual(self.ship(cockpit="1.0.4"), "1.0.1")
        self.assertEqual(self.ship(cockpit="1.0.5", gateway="1.3.0"), "1.1.0")
        self.assertEqual(self.ship(ledger="3.0.0", gateway="1.3.1"), "2.0.0")

    # @verifies REQ-0004: what an operator must change raises the major number, but only together with a component
    def test_a_change_for_operators_is_major(self) -> None:
        changes = {
            "setting": lambda: self.edge(settings=f"{SETTINGS}\nNEW: ${{NEW:?}}"),
            "example": lambda: self.edge(postgres="20"),
            "minimum": lambda: self.write(OLDEST_POSTGRES, "image: docker.io/library/postgres:18-alpine"),
            "cli": lambda: self.write("state/cli.json", '{"minimum": "4.10.0", "tested": "4.10.0", "limits": []}'),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.setUp()
                _ = self.ship()
                change()
                self.assertIsNone(self.platform.prepare("", ""))
                self.assertEqual(self.ship(cockpit="1.0.1"), "2.0.0")

    # @verifies REQ-0004: a maintainer can hold a component back, raise the number and force a version
    def test_the_inputs(self) -> None:
        _ = self.ship()
        self.world.newest |= {"ledger": "2.0.0", "cockpit": "1.0.1"}
        held = self.plan("ledger=1.0.0")
        self.assertEqual((held["manifest"]["version"], held["manifest"]["images"]["ledger"]["version"]), ("1.0.1", "1.0.0"))
        self.assertEqual(self.plan("ledger=1.0.0", "minor")["manifest"]["version"], "1.1.0")
        self.assertEqual(self.plan("", "patch")["manifest"]["version"], "2.0.0")
        self.world.newest = dict.fromkeys(COMPONENTS, "1.0.0")
        self.assertEqual(self.plan("", "patch")["manifest"]["version"], "1.0.1")

    # @verifies REQ-0004: a step back, changed content and a blocked version are refused
    def test_a_bad_candidate_is_refused(self) -> None:
        _ = self.ship(ledger="1.1.0")
        self.world.newest["ledger"] = "1.0.9"
        with self.assertRaisesRegex(RefusedError, "went back"):
            _ = self.plan()
        self.world.newest["ledger"] = "1.2.0"
        self.write("state/blocked.json", '["ledger 1.2.0"]')
        with self.assertRaisesRegex(RefusedError, "blocked"):
            _ = self.plan()
        self.world.newest["ledger"] = "1.1.0"
        self.world.tags[f"{REGISTRY}/ledger:v1.1.0"] = digest("ledger", "other")
        with self.assertRaisesRegex(RefusedError, "is not the one"):
            _ = self.plan()

    # @verifies REQ-0005: after an interruption at any point the same run or the next one finishes the version
    def test_every_interruption_can_be_continued(self) -> None:
        points = ["release create", "ledger:1.0.0-platform ghcr", "cockpit:1.0.0-platform ghcr", "release edit"]
        for point in points:
            for by in ("same run", "next run"):
                with self.subTest(point, by=by):
                    self.setUp()
                    plan = self.plan()
                    self.world.broken = point
                    with mock.patch.object(platform_release, "ATTEMPTS", 1), self.assertRaises(subprocess.CalledProcessError):
                        self.platform.publish(plan, dry_run=False)
                    following = plan if by == "same run" else self.plan()
                    self.platform.publish(following, dry_run=False)
                    self.assertEqual(following["manifest"], plan["manifest"])
                    self.assertEqual([release["draft"] for release in self.world.releases], [False])
                    self.assertEqual(len(self.world.tags), len(COMPONENTS))

    # @verifies REQ-0005: a tag that fails for a moment is set again
    def test_a_tag_is_tried_again(self) -> None:
        self.world.broken = "imagetools create"
        self.assertEqual(self.ship(), "1.0.0")

    # @verifies REQ-0005: an unfinished version comes first and takes no inputs, a draft without files does not count
    def test_a_draft_comes_first(self) -> None:
        plan = self.plan()
        self.world.broken = "release edit"
        with self.assertRaises(subprocess.CalledProcessError):
            self.platform.publish(plan, dry_run=False)
        self.world.newest["ledger"] = "2.0.0"
        self.assertEqual(self.plan()["manifest"], plan["manifest"])
        with self.assertRaisesRegex(RefusedError, "unfinished"):
            _ = self.plan("ledger=2.0.0")
        self.world.releases[0]["assets"] = []
        self.world.tags.clear()
        self.assertEqual(self.plan()["manifest"]["images"]["ledger"]["version"], "2.0.0")

    # @verifies REQ-0005: tags never change, and a used number is skipped
    def test_tags_never_change(self) -> None:
        plan = self.plan()
        name = f"{REGISTRY}/cockpit:1.0.0-platform"
        self.world.tags[name] = digest("cockpit", "other")
        with self.assertRaisesRegex(RefusedError, "other content"):
            self.platform.publish(plan, dry_run=False)
        self.assertEqual(self.world.tags, {name: digest("cockpit", "other")})
        self.assertEqual(self.world.releases, [])
        self.assertEqual(self.plan()["manifest"]["version"], "1.0.1")

    # @verifies REQ-0005: an old run cannot publish after a newer version, a repeated one changes nothing
    def test_an_old_run_is_refused(self) -> None:
        _ = self.ship()
        self.world.newest["ledger"] = "1.1.0"
        old = self.plan()
        self.assertEqual(self.ship(ledger="1.2.0"), "1.1.0")
        with self.assertRaisesRegex(RefusedError, "Start a new run"):
            self.platform.publish({**old, "manifest": {**old["manifest"], "version": "1.0.9"}}, dry_run=False)

    # @verifies REQ-0005: a dry run changes nothing
    def test_a_dry_run_changes_nothing(self) -> None:
        self.platform.publish(self.plan(), dry_run=True)
        self.assertEqual((self.world.releases, self.world.tags), ([], {}))

    # @verifies REQ-0003: updates start from the last usable version and the first one of the major
    def test_the_versions_to_update_from(self) -> None:
        for patch in range(4):
            _ = self.ship(cockpit=f"1.0.{patch}")
        self.world.releases[-1]["prerelease"] = True
        self.world.contracting = {"1.1.0": "20270101000000 1.1.0"}
        self.world.newest["cockpit"] = "1.0.9"
        self.assertEqual([(start["name"], start["back"]) for start in self.plan()["starts"]], [("1.0.2", True), ("1.0.0", True)])
        self.world.newest["ledger"] = "1.1.0"
        self.assertEqual([start["back"] for start in self.plan()["starts"]], [False, False])
        self.world.newest["ledger"] = "2.0.0"
        self.assertEqual([start["name"] for start in self.plan()["starts"]], ["1.0.2"])

    # @verifies REQ-0006: each gateway of the major and the last version before it, without those that a limit excludes
    def test_the_versions_that_a_new_cli_serves(self) -> None:
        self.assertEqual(self.platform.served_by_cli([]), [])
        for gateway, cockpit in (("1.0.0", "1.0.0"), ("1.1.0", "1.0.0"), ("2.0.0", "1.0.0"), ("2.0.0", "1.0.1"), ("2.0.1", "1.0.1")):
            _ = self.ship(gateway=gateway, cockpit=cockpit)
        published = self.platform.releases()
        self.assertEqual([target["name"] for target in self.platform.served_by_cli(published)], ["2.0.2", "2.0.1", "1.1.0"])
        limits = '[{"platform": "2.0.1", "before": "6.0.0"}, {"platform": "1.9.0", "before": "5.0.0"}]'
        for tested, expected in (("5.0.0", ["2.0.2", "2.0.1"]), ("6.0.0", ["2.0.2"])):
            self.write("state/cli.json", f'{{"minimum": "4.9.0", "tested": "{tested}", "limits": {limits}}}')
            self.assertEqual([target["name"] for target in self.platform.served_by_cli(published)], expected)


if __name__ == "__main__":
    _ = unittest.main()
