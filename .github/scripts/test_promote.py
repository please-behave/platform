import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, urlsplit

import platform_state
from promote import Promotion, PromotionError, Release, proposal
from test_platform_state import COMPOSE, SETTINGS, edge_state, github

REPOSITORY = "please-behave/platform"
OLD, TESTED, UNTESTED, ELSEWHERE = "a" * 40, "b" * 40, "c" * 40, "d" * 40
MAIN = [OLD, UNTESTED, TESTED]


class World:
    """GitHub and the registry, as far as the commands of a promotion reach them."""

    def __init__(self) -> None:
        self.releases: list[Release] = []
        self.assets: dict[str, dict[str, str]] = {}
        self.notes: dict[str, str] = {}
        self.tags: dict[str, str] = {}
        self.broken: set[str] = set()
        self.writes: list[str] = []

    def run(self, command: list[str]) -> str:
        if command[:2] == ["gh", "api"]:
            path = next(argument for argument in command if argument.startswith("repos/"))
            own = path.removeprefix(f"repos/{REPOSITORY}/")
            return github(command) if own == path else self.api(own)
        if command[:2] == ["gh", "release"]:
            return self.release(command[2], command[3], command)
        return self.registry(command[3], command)

    def api(self, path: str) -> str:
        kind, _, rest = path.partition("/")
        if kind == "commits":
            return f"{rest}\n"
        if kind == "compare":
            base, head = rest.split("...")
            return self.compare(base, MAIN[-1] if head == "main" else head)
        if kind == "actions":
            return "1" if f"head_sha={TESTED}" in rest or f"head_sha={OLD}" in rest else "0"
        if kind == "contents":
            return COMPOSE if rest.startswith(platform_state.COMPOSE) else SETTINGS
        return json.dumps(self.releases)

    @staticmethod
    def compare(base: str, head: str) -> str:
        if base not in MAIN:
            return "diverged"
        distance = MAIN.index(head) - MAIN.index(base)
        return "identical" if distance == 0 else "ahead" if distance > 0 else "behind"

    def release(self, action: str, tag: str, command: list[str]) -> str:
        if action == "download":
            return self.assets[tag]["platform.json"]
        self.writes.append(f"{action} {tag}")
        if action == "delete":
            self.releases = [release for release in self.releases if release["tag_name"] != tag]
        elif action == "create":
            self.assets[tag] = {Path(path).name: Path(path).read_text(encoding="utf-8") for path in command[4:6]}
            self.notes[tag] = Path(command[command.index("--notes-file") + 1]).read_text(encoding="utf-8")
            target = command[command.index("--target") + 1]
            self.releases.append({"tag_name": tag, "draft": "--draft" in command, "target_commitish": target})
        else:
            for release in self.releases:
                release["draft"] = release["draft"] and release["tag_name"] != tag
        return ""

    def registry(self, action: str, command: list[str]) -> str:
        if action == "inspect":
            if command[4] not in self.tags:
                raise subprocess.CalledProcessError(1, command)
            return f"{self.tags[command[4]]}\n"
        tag, source = command[5], command[6]
        if tag in self.broken:
            raise subprocess.CalledProcessError(1, command)
        self.writes.append(f"tag {tag}")
        self.tags[tag] = source.partition("@")[2]
        return ""


class PromotionTest(unittest.TestCase):
    def __init__(self, *arguments: str) -> None:
        super().__init__(*arguments)
        self.world: World = World()
        self.reported: list[str] = []
        self.promotion: Promotion = Promotion(REPOSITORY, self.world.run, self.reported.append)

    def promote(self, commit: str = TESTED) -> None:
        self.promotion.promote(commit, dry_run=False)

    def assert_every_tag_moved(self) -> None:
        digests = {f"ghcr.io/please-behave/{name}:platform": image["digest"] for name, image in edge_state()["images"].items()}
        self.assertEqual(self.world.tags, digests)

    # @verifies REQ-0004: A dry run shows the manifest and the tag changes and writes nothing.
    def test_dry_run_writes_nothing(self) -> None:
        self.promotion.promote(TESTED, dry_run=True)
        self.assertEqual(self.world.writes, [])
        shown = "\n".join(self.reported)
        self.assertIn('"ledger_migration": "20261229000000"', shown)
        self.assertIn(f"| ghcr.io/please-behave/cockpit:platform | none | {edge_state()['images']['cockpit']['digest']} |", shown)
        self.assertIn("## Before you update", shown)

    # @verifies REQ-0004: The release is published from a draft before the first tag moves, and every tag gets its digest.
    def test_promotion_publishes_the_release_before_the_tags(self) -> None:
        self.promote()
        self.assertEqual(self.world.writes[:3], ["create platform-1", "edit platform-1", "tag ghcr.io/please-behave/ledger:platform"])
        self.assertEqual(self.world.releases, [{"tag_name": "platform-1", "draft": False, "target_commitish": TESTED}])
        self.assertEqual(json.loads(self.world.assets["platform-1"]["platform.json"]), edge_state())
        self.assertEqual(self.world.assets["platform-1"]["images.env"], platform_state.environment(edge_state()))
        self.assert_every_tag_moved()

    # @verifies REQ-0004: A failure at the third image names the images that carry the state, and a second run only completes the tags.
    def test_failed_tag_is_completed_by_a_second_run(self) -> None:
        self.world.broken = {"ghcr.io/please-behave/github-collector:platform"}
        with self.assertRaisesRegex(PromotionError, "of github-collector could not be moved.*already carry it: ledger, gateway[.]"):
            self.promote()
        self.world.broken.clear()
        self.world.writes.clear()
        self.promote()
        self.assertEqual(
            self.world.writes, ["tag ghcr.io/please-behave/github-collector:platform", "tag ghcr.io/please-behave/cockpit:platform"]
        )
        self.assertEqual(len(self.world.releases), 1)
        self.assert_every_tag_moved()

    # @verifies REQ-0004: A tag that carries another digest than the manifest fails the run.
    def test_wrong_digest_behind_a_tag_fails(self) -> None:
        def altered(command: list[str]) -> str:
            result = self.world.run(command)
            return "sha256:other\n" if "inspect" in command and result else result

        with self.assertRaisesRegex(PromotionError, "of ledger could not be moved.*already carry it: none"):
            Promotion(REPOSITORY, altered, self.reported.append).promote(TESTED, dry_run=False)

    # @verifies REQ-0004: A commit without a successful compatibility test or outside main is refused before anything is written.
    def test_untested_and_foreign_commits_are_refused(self) -> None:
        for commit, reason in ((UNTESTED, "no successful compatibility test"), (ELSEWHERE, "not on main"), ("main", "no commit hash")):
            with self.subTest(commit=commit), self.assertRaisesRegex(PromotionError, reason):
                self.promote(commit)
        self.assertEqual(self.world.writes, [])

    def test_leftover_draft_is_replaced(self) -> None:
        self.world.releases = [{"tag_name": "platform-1", "draft": True, "target_commitish": OLD}]
        self.promote()
        self.assertEqual(self.world.writes[:2], ["delete platform-1", "create platform-1"])
        self.assertEqual(self.world.releases, [{"tag_name": "platform-1", "draft": False, "target_commitish": TESTED}])

    def test_next_state_counts_on_and_explains_the_update(self) -> None:
        self.promote(OLD)
        manifest = edge_state()
        manifest["ledger_migration"] = "20261221000000"
        manifest["stop"] = True
        self.world.assets["platform-1"]["platform.json"] = json.dumps(manifest)
        self.promote()
        self.assertEqual(self.world.releases[-1]["tag_name"], "platform-2")
        text = self.world.notes["platform-2"]
        self.assertTrue(text.startswith("## Before you update"))
        self.assertIn("pending. The database goes from 20261221000000 to 20261229000000", text)
        self.assertIn("platform-1 must run completely first", text)
        self.assertIn("Order:", text)
        with self.assertRaisesRegex(PromotionError, "already an older state"):
            self.promote(OLD)

    def test_commit_before_the_newest_state_is_refused(self) -> None:
        self.promote()
        with self.assertRaisesRegex(PromotionError, "older than platform-1"):
            self.promote(OLD)

    def test_adopting_a_state_pins_its_images(self) -> None:
        self.promote()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("compose/compose.platform.yaml", "tests/previous.env", platform_state.SETTINGS):
                (root / name).parent.mkdir(exist_ok=True)
                _ = shutil.copy(platform_state.ROOT / name, root / name)
            self.promotion.adopt(root)
            self.promotion.adopt(root)
            compose = (root / "compose/compose.platform.yaml").read_text(encoding="utf-8")
            previous = (root / "tests/previous.env").read_text(encoding="utf-8")
            settings = cast("dict[str, object]", json.loads((root / platform_state.SETTINGS).read_text(encoding="utf-8")))
        self.assertEqual(previous, platform_state.environment(edge_state()))
        self.assertFalse(settings["stop"])
        for name, image in edge_state()["images"].items():
            self.assertEqual(compose.count(f":-ghcr.io/please-behave/{name}:platform@{image['digest']}}}"), 2 if name == "ledger" else 1)

    def test_link_opens_the_filled_pull_request_form(self) -> None:
        link = proposal(REPOSITORY, "platform-1")
        self.assertRegex(link, r"^\[[^\]]+\]\([^\s()]+\)\n$")
        form = urlsplit(link.partition("](")[2].removesuffix(")\n"))
        self.assertEqual(form.path, f"/{REPOSITORY}/compare/main...adopt/platform-1")
        fields = parse_qs(form.query)
        self.assertEqual(fields["expand"], ["1"])
        self.assertEqual(fields["title"], ["chore(state): test updates from platform-1"])
        self.assertIn("`compose.platform.yaml`", fields["body"][0])


if __name__ == "__main__":
    _ = unittest.main()
