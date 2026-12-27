"""Compose, test and publish the next platform version, see docs/publish.md.

platform_release.py edge                  the images of compose.edge.yaml, for the tests of a change
platform_release.py prepare               the next platform version, or the end when nothing changed
platform_release.py publish [--dry-run]   the version that `prepare` composed and the tests passed

The inputs come from the environment: VERSIONS, AT_LEAST, UPDATE_FROM and, for `publish`, PLAN.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict, cast

from versions import COMPONENTS, REGISTRY, Images, RefusedError, Run, choose, digest_of, number, pinned, run

ROOT = Path(__file__).resolve().parents[2]
EDGE = "compose/compose.edge.yaml"
OLDEST_POSTGRES = "tests/compose.oldest-postgres.yaml"
FIRST = "1.0.0"
JUMPS = ("major", "minor", "patch")
ATTEMPTS = 5
ASSETS = 2


class Postgres(TypedDict):
    minimum: int
    example: int


class Manifest(TypedDict):
    """The content of platform.json."""

    version: str
    images: Images
    cli_minimum: str
    postgres: Postgres
    settings: list[str]


class Start(TypedDict):
    """A version that the test updates, and whether it can go back afterwards."""

    name: str
    images: Images
    release: str
    back: bool


class Limit(TypedDict):
    """The CLI from `before` on no longer works with the platform versions up to `platform`."""

    platform: str
    before: str


class CliRange(TypedDict):
    """The content of state/cli.json."""

    minimum: str
    tested: str
    limits: list[Limit]


class Target(TypedDict):
    """A published version that has to work with a newer CLI."""

    name: str
    images: Images


class Plan(TypedDict):
    """What the jobs of one run hand on."""

    manifest: Manifest
    base: str
    starts: list[Start]
    reasons: list[str]


class Asset(TypedDict):
    name: str


class Release(TypedDict):
    tag_name: str
    assets: list[Asset]
    draft: bool
    prerelease: bool


def tag(component: str, version: str) -> str:
    return f"{REGISTRY}/{component}:{version}-platform"


def compose_file(manifest: Manifest, edge: str) -> str:
    """Return the Compose file of a platform version: edge with the image tags of the version."""
    _, _, services = edge.partition("\n")
    for component in COMPONENTS:
        image = f"{tag(component, manifest['version'])}@{manifest['images'][component]['digest']}"
        services = re.sub(rf"{re.escape(REGISTRY)}/{component}:\S+", image, services)
    return f"# Please Behave platform {manifest['version']}. Settings and updates: https://github.com/please-behave/platform\n{services}"


def describe(images: Images, root: Path) -> Manifest:
    """Return the manifest of these images with the settings of this commit. The version is still open."""
    compose = (root / EDGE).read_text(encoding="utf-8")
    cli = cli_range(root)
    oldest = (root / OLDEST_POSTGRES).read_text(encoding="utf-8")
    example, minimum = (re.search(r"library/postgres:(\d+)", text) for text in (compose, oldest))
    if example is None or minimum is None:
        message = "A Compose file names no PostgreSQL image"
        raise RefusedError(message)
    return {
        "version": "",
        "images": images,
        "cli_minimum": cli["minimum"],
        "postgres": {"minimum": int(minimum[1]), "example": int(example[1])},
        "settings": sorted(set(re.findall(r"\$\{([A-Z_]+):\?", compose))),
    }


def cli_range(root: Path) -> CliRange:
    return cast("CliRange", json.loads((root / "state/cli.json").read_text(encoding="utf-8")))


def supports(cli: CliRange, version: str) -> bool:
    """Return whether the newest CLI is meant to work with a platform version."""
    limits = [number(limit["before"]) for limit in cli["limits"] if number(version) <= number(limit["platform"])]
    return not limits or number(cli["tested"]) < min(limits)


def compare(base: Manifest, following: Manifest) -> tuple[bool, dict[str, int]]:
    """Return whether a component changed, and each reason for a higher number with its jump, 0 for major."""
    reasons: dict[str, int] = {}
    for component in COMPONENTS:
        before, after = base["images"][component], following["images"][component]
        old, new = number(before["version"]), number(after["version"])
        if new < old:
            message = f"{component} went back from {before['version']} to {after['version']}. Release a newer {component} instead."
            raise RefusedError(message)
        if new == old and before["digest"] != after["digest"]:
            message = f"The image of {component} {after['version']} is not the one of platform {base['version']}"
            raise RefusedError(message)
        if new != old:
            reasons[f"{component} {before['version']} to {after['version']}"] = next(i for i in range(3) if new[i] != old[i])
    changed = bool(reasons)
    added = sorted(set(following["settings"]) - set(base["settings"]))
    if added:
        reasons[f"new required settings {', '.join(added)}"] = 0
    if number(following["cli_minimum"]) > number(base["cli_minimum"]):
        reasons[f"the CLI must be {following['cli_minimum']} or newer"] = 0
    if following["postgres"]["minimum"] > base["postgres"]["minimum"]:
        reasons[f"PostgreSQL must be {following['postgres']['minimum']} or newer"] = 0
    if following["postgres"]["example"] != base["postgres"]["example"]:
        reasons[f"the example uses PostgreSQL {following['postgres']['example']}"] = 0
    return changed, reasons


def raised(version: str, jump: int) -> str:
    digits = list(number(version))
    digits[jump] += 1
    digits[jump + 1 :] = [0] * (2 - jump)
    return ".".join(map(str, digits))


class Platform:
    """The platform versions on GitHub and in the registry."""

    def __init__(self, repository: str, execute: Run, report: Callable[[str], None], root: Path = ROOT) -> None:
        self.repository: str = repository
        self.execute: Run = execute
        self.report: Callable[[str], None] = report
        self.root: Path = root

    def releases(self) -> list[Release]:
        """Return all platform versions, the newest first. A draft without its files never got a tag and does not count."""
        pages = self.execute(["gh", "api", "--paginate", "--slurp", f"repos/{self.repository}/releases?per_page=100"])
        found = [release for page in cast("list[list[Release]]", json.loads(pages)) for release in page]
        complete = [release for release in found if not release["draft"] or len(release["assets"]) == ASSETS]
        versions = [release for release in complete if re.fullmatch(r"v\d+\.\d+\.\d+", release["tag_name"])]
        return sorted(versions, key=lambda release: number(release["tag_name"][1:]), reverse=True)

    def manifest(self, name: str) -> Manifest:
        command = ["gh", "release", "download", name, "--repo", self.repository, "--pattern", "platform.json", "--output", "-"]
        return cast("Manifest", json.loads(self.execute(command)))

    def contracting(self, ledger: str) -> set[str]:
        """Return the migrations of a ledger after which an older ledger may no longer run."""
        path = f"repos/please-behave/ledger/contents/migrations/contracting.txt?ref=v{ledger}"
        lines = self.execute(["gh", "api", "-H", "Accept: application/vnd.github.raw", path]).splitlines()
        return {line for line in lines if line and not line.startswith("#")}

    def start(self, name: str, images: Images, target: Images, release: str) -> Start:
        old, new = images["ledger"]["version"], target["ledger"]["version"]
        return {"name": name, "images": images, "release": release, "back": self.contracting(old) == self.contracting(new)}

    def starts(self, published: list[Release], target: Manifest) -> list[Start]:
        """Return the last version and the first one from which an operator may go straight to the target."""
        usable = [release for release in published if not release["prerelease"]]
        major = number(target["version"])[0]
        same = [release for release in usable if number(release["tag_name"][1:])[0] == major]
        names = dict.fromkeys(release["tag_name"] for release in [*usable[:1], *same[-1:]])
        return [self.start(name[1:], self.manifest(name)["images"], target["images"], name) for name in names]

    def served_by_cli(self, published: list[Release]) -> list[Target]:
        """Return the versions that the newest CLI has to work with, one for each gateway, because it talks to nothing else."""
        usable = [release["tag_name"] for release in published if not release["prerelease"]]
        major = number(usable[0][1:])[0] if usable else 0
        current = [name for name in usable if number(name[1:])[0] == major]
        gateways: dict[str, Target] = {}
        for name in usable[: len(current) + 1]:
            images = self.manifest(name)["images"]
            if supports(cli_range(self.root), name[1:]):
                _ = gateways.setdefault(images["gateway"]["version"], {"name": name[1:], "images": images})
        return list(gateways.values())

    def check_blocked(self, images: Images) -> None:
        blocked = cast("list[str]", json.loads((self.root / "state/blocked.json").read_text(encoding="utf-8")))
        for component, image in images.items():
            if f"{component} {image['version']}" in blocked:
                message = f"{component} {image['version']} is blocked in state/blocked.json. Release a newer one or name another version."
                raise RefusedError(message)

    def check_tags(self, manifest: Manifest) -> list[str]:
        """Return the components whose tag is still missing. A tag with other content is never replaced."""
        missing: list[str] = []
        for component in COMPONENTS:
            name = tag(component, manifest["version"])
            found = digest_of(name, self.execute)
            if found is None:
                missing.append(component)
            elif found != manifest["images"][component]["digest"]:
                message = f"{name} exists with other content. Published tags never change."
                raise RefusedError(message)
        return missing

    def free(self, version: str, manifest: Manifest) -> str:
        """Return the version, or the next one when a deleted draft left tags of it behind."""
        while any(digest_of(tag(component, version), self.execute) for component in manifest["images"]):
            version = raised(version, JUMPS.index("patch"))
        return version

    def prepare(self, named: str, at_least: str) -> Plan | None:
        releases = self.releases()
        published = [release for release in releases if not release["draft"]]
        base = published[0]["tag_name"] if published else ""
        drafts = [release["tag_name"] for release in releases if release["draft"]]
        if drafts:
            if named or at_least:
                message = f"{drafts[0]} is unfinished. Start the workflow without inputs to finish it, or delete the draft."
                raise RefusedError(message)
            manifest = self.manifest(drafts[0])
            return {"manifest": manifest, "base": base, "starts": self.starts(published, manifest), "reasons": ["finishes the draft"]}
        manifest = describe(choose(named, self.execute), self.root)
        self.check_blocked(manifest["images"])
        if not base:
            manifest["version"] = self.free(FIRST, manifest)
            return {"manifest": manifest, "base": base, "starts": [], "reasons": ["the first version"]}
        previous = self.manifest(base)
        _ = self.check_tags(previous)
        changed, reasons = compare(previous, manifest)
        if at_least:
            reasons[f"at least {at_least} was asked for"] = JUMPS.index(at_least)
        elif not changed:
            return None
        manifest["version"] = self.free(raised(previous["version"], min(reasons.values())), manifest)
        texts = [f"{JUMPS[jump]}: {reason}" for reason, jump in reasons.items()]
        return {"manifest": manifest, "base": base, "starts": self.starts(published, manifest), "reasons": texts}

    def notes(self, plan: Plan) -> str:
        manifest = plan["manifest"]
        guide = f"https://github.com/{self.repository}/blob/v{manifest['version']}/docs"
        lines = [f"[Install]({guide}/install.md) · [Update]({guide}/update.md)", "", "| Component | Version |", "| --- | --- |"]
        for component, image in manifest["images"].items():
            release = f"https://github.com/please-behave/{component}/releases/tag/v{image['version']}"
            lines.append(f"| {component} | [{image['version']}]({release}) |")
        ranges = f"https://github.com/{self.repository}/blob/main/docs/versions.md#cli"
        lines += [
            f"| CLI | {manifest['cli_minimum']} or newer, see [known limits]({ranges}) |",
            f"| PostgreSQL | {manifest['postgres']['minimum']} or newer |",
            "",
            "Why this number: " + "; ".join(plan["reasons"]) + ".",
        ]
        if plan["starts"]:
            tested = ", ".join(start["name"] for start in plan["starts"])
            way = "is possible" if plan["starts"][0]["back"] else "needs the backup, because older ledgers cannot use the new schema"
            lines += ["", f"Tested updates: from {tested}. Going back to {plan['starts'][0]['name']} {way}."]
        return "\n".join(lines) + "\n"

    def draft(self, plan: Plan) -> None:
        manifest = plan["manifest"]
        name = f"v{manifest['version']}"
        target = ["--repo", self.repository]
        found = next((release for release in self.releases() if release["tag_name"] == name), None)
        if found and self.manifest(name) == manifest:
            return
        if found:
            message = f"There is a draft {name} with other content. Delete it or start the workflow without inputs."
            raise RefusedError(message)
        with tempfile.TemporaryDirectory() as directory:
            files = {
                "platform.json": json.dumps(manifest, indent=2) + "\n",
                "compose.yaml": compose_file(manifest, (self.root / EDGE).read_text(encoding="utf-8")),
                "notes.md": self.notes(plan),
            }
            for file, text in files.items():
                _ = (Path(directory) / file).write_text(text, encoding="utf-8")
            # GitHub refuses the token of a workflow for a commit whose workflow files differ from main.
            options = ["--draft", "--target", "main", "--title", manifest["version"], "--notes-file", f"{directory}/notes.md"]
            assets = [f"{directory}/compose.yaml", f"{directory}/platform.json"]
            _ = self.execute(["gh", "release", "create", name, *assets, *target, *options])

    def set_tag(self, manifest: Manifest, component: str) -> None:
        name = tag(component, manifest["version"])
        source = f"{REGISTRY}/{component}@{manifest['images'][component]['digest']}"
        for attempt in range(1, ATTEMPTS + 1):
            try:
                _ = self.execute(["docker", "buildx", "imagetools", "create", "--tag", name, source])
            except subprocess.CalledProcessError:
                if attempt == ATTEMPTS:
                    raise
                time.sleep(2 * attempt)
            else:
                return

    def publish(self, plan: Plan, *, dry_run: bool) -> None:
        manifest = plan["manifest"]
        name = f"v{manifest['version']}"
        published = [release["tag_name"] for release in self.releases() if not release["draft"]]
        newest = published[0] if published else ""
        if newest == name and self.manifest(name) == manifest:
            self.report(f"{manifest['version']} is already published.")
            return
        if newest != plan["base"]:
            message = f"{newest} was published since this run began. Start a new run."
            raise RefusedError(message)
        missing = self.check_tags(manifest)
        self.report(f"# {manifest['version']}{' (dry run)' if dry_run else ''}\n\n{self.notes(plan)}")
        self.report("\n".join(f"- {tag(component, manifest['version'])}" for component in missing))
        if dry_run:
            return
        self.draft(plan)
        for component in missing:
            self.set_tag(manifest, component)
        if self.check_tags(manifest):
            message = "The registry does not show all tags yet. Run the failed job again."
            raise RefusedError(message)
        _ = self.execute(["gh", "release", "edit", name, "--repo", self.repository, "--draft=false", "--latest"])


def summarize(text: str) -> None:
    print(text)
    with Path(os.environ.get("GITHUB_STEP_SUMMARY", os.devnull)).open("a", encoding="utf-8") as file:
        _ = file.write(f"{text}\n\n")


def hand_on(plan: Plan | None, served: list[Target] | None = None) -> None:
    """Give the plan to the other jobs of the run."""
    values = {"release": json.dumps(plan is not None), "served": json.dumps(served or [])}
    if plan:
        versions = " · ".join(f"{name} {image['version']}" for name, image in plan["manifest"]["images"].items())
        summarize(f"**{plan['manifest']['version'] or 'Edge'}**: {versions}")
        updates = [{"start": start, "options": option} for start in plan["starts"] for option in ("", "--failing-migration")]
        updates += [{"start": start, "options": "--and-back"} for start in plan["starts"] if start["back"]]
        values |= {"plan": json.dumps(plan), "target": json.dumps({"images": plan["manifest"]["images"]}), "updates": json.dumps(updates)}
    with Path(os.environ.get("GITHUB_OUTPUT", os.devnull)).open("a", encoding="utf-8") as file:
        _ = file.write("".join(f"{key}={value}\n" for key, value in values.items()))


def main(command: str, *options: str) -> None:
    platform = Platform(os.environ["GITHUB_REPOSITORY"], run, summarize)
    named, asked, before = (os.environ.get(name, "").strip() for name in ("VERSIONS", "AT_LEAST", "UPDATE_FROM"))
    at_least = asked if asked in JUMPS else ""
    if command == "edge":
        images = choose(named, run) if named else pinned((ROOT / EDGE).read_text(encoding="utf-8"))
        manifest = describe(images, ROOT)
        published = [release for release in platform.releases() if not release["draft"]]
        manifest["version"] = published[0]["tag_name"][1:] if published else FIRST
        starts = [platform.start(before, choose(before, run), images, "")] if before else platform.starts(published, manifest)
        hand_on({"manifest": manifest, "base": "", "starts": starts, "reasons": []}, platform.served_by_cli(published))
    elif command == "prepare":
        plan = platform.prepare(named, at_least)
        if plan is None:
            summarize("No component changed since the last platform version. There is nothing to release.")
        hand_on(plan)
    else:
        platform.publish(cast("Plan", json.loads(os.environ["PLAN"])), dry_run="--dry-run" in options)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except RefusedError as refused:
        summarize(f"::error::{refused}")
        sys.exit(1)
    except subprocess.CalledProcessError as error:
        summarize(f"::error::{' '.join(cast('list[str]', error.cmd)[:4])} failed: {cast('str', error.stderr)}")
        sys.exit(1)
