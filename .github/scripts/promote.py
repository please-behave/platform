"""Publish the edge versions of a commit as the next platform state, or adopt the newest state in this repository."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict, cast
from urllib.parse import quote, urlencode

import platform_state
from platform_state import COMPONENTS, Manifest, Run

WORKFLOW = "compatibility.yml"
REFUSED = 1


class Release(TypedDict):
    tag_name: str
    draft: bool
    target_commitish: str


class PromotionError(Exception):
    """The promotion cannot go on; the message tells the maintainer why."""


def tag_of(state: int) -> str:
    return f"platform-{state}"


def number_of(release: Release) -> int:
    match = re.fullmatch(r"platform-(\d+)", release["tag_name"])
    return int(match[1]) if match else 0


def pinned(manifest: Manifest, component: str) -> str:
    return f"ghcr.io/please-behave/{component}@{manifest['images'][component]['digest']}"


def moving(component: str) -> str:
    return f"ghcr.io/please-behave/{component}:platform"


def notes(manifest: Manifest, previous: Manifest | None, repository: str) -> str:
    state = manifest["state"]
    guide = f"https://github.com/{repository}/blob/{tag_of(state)}/docs/update.md"
    lines = ["## Before you update", ""]
    if previous is None:
        lines += [f"- **Way:** this is the first state. [Before the first state]({guide}#before-the-first-state) names the way to it."]
    elif previous["ledger_migration"] == manifest["ledger_migration"]:
        lines += [f"- **Migration:** none since {tag_of(previous['state'])}."]
    else:
        lines += [f"- **Migration:** pending. The database goes from {previous['ledger_migration']} to {manifest['ledger_migration']}."]
    if previous is not None and previous["stop"]:
        lines += [f"- **Stop before this state:** {tag_of(previous['state'])} must run completely first."]
    if manifest["stop"]:
        lines += ["- **This state is a stop:** run it completely before you install a later one."]
    lines += [f"- **Order:** ledger, gateway, collector, cockpit, then the CLI. See [Update]({guide}).", "", "## Versions", ""]
    lines += ["| Component | Version |", "| --- | --- |"]
    lines += [f"| {component} | {image['version']} |" for component, image in manifest["images"].items()]
    lines += [f"| CLI | {manifest['cli']['from']} to {manifest['cli']['to']} |", f"| PostgreSQL | {manifest['postgres']} |"]
    return "\n".join(lines) + "\n"


def proposal(repository: str, state: str) -> str:
    fields = {
        "expand": "1",
        "title": f"chore(state): test updates from {state}",
        "body": f"Makes {state} the previous state of the compatibility test and the default of `compose.platform.yaml`.",
    }
    form = f"https://github.com/{repository}/compare/main...adopt/{state}?{urlencode(fields, quote_via=quote)}"
    return f"[Open the pull request that adopts {state}]({form})\n"


class Promotion:
    def __init__(self, repository: str, execute: Run, report: Callable[[str], None]) -> None:
        self.repository: str = repository
        self.execute: Run = execute
        self.report: Callable[[str], None] = report

    def api(self, path: str, *options: str) -> str:
        return self.execute(["gh", "api", f"repos/{self.repository}/{path}", *options]).strip()

    def file(self, path: str, commit: str) -> str:
        return self.api(f"contents/{path}?ref={commit}", "-H", "Accept: application/vnd.github.raw")

    def tested_commit(self, commit: str) -> str:
        if re.fullmatch(r"[0-9a-f]{7,40}", commit) is None:
            message = f"{commit!r} is no commit hash"
            raise PromotionError(message)
        sha = self.api(f"commits/{commit}", "--jq", ".sha")
        if self.api(f"compare/{sha}...main", "--jq", ".status") not in {"ahead", "identical"}:
            message = f"{sha} is not on main"
            raise PromotionError(message)
        if self.api(f"actions/workflows/{WORKFLOW}/runs?head_sha={sha}&status=success", "--jq", ".total_count") == "0":
            message = f"{sha} has no successful compatibility test"
            raise PromotionError(message)
        return sha

    def releases(self) -> list[Release]:
        found = cast("list[Release]", json.loads(self.api("releases?per_page=100")))
        return sorted((release for release in found if number_of(release)), key=number_of)

    def newest(self) -> Release | None:
        return next((release for release in reversed(self.releases()) if not release["draft"]), None)

    def manifest(self, tag: str) -> Manifest:
        command = ["gh", "release", "download", tag, "--repo", self.repository, "--pattern", "platform.json", "--output", "-"]
        return cast("Manifest", json.loads(self.execute(command)))

    def next_state(self, sha: str, newest: Release | None) -> Manifest:
        if any(release["target_commitish"] == sha and not release["draft"] for release in self.releases()):
            message = f"{sha} is already an older state"
            raise PromotionError(message)
        if newest and self.api(f"compare/{newest['target_commitish']}...{sha}", "--jq", ".status") != "ahead":
            message = f"{sha} is older than {newest['tag_name']}"
            raise PromotionError(message)
        compose, settings = self.file(platform_state.COMPOSE, sha), self.file(platform_state.SETTINGS, sha)
        return platform_state.build(number_of(newest) + 1 if newest else 1, compose, settings, self.execute)

    def publish(self, manifest: Manifest, sha: str, text: str) -> None:
        tag = tag_of(manifest["state"])
        target = ["--repo", self.repository]
        if any(release["tag_name"] == tag for release in self.releases()):
            _ = self.execute(["gh", "release", "delete", tag, *target, "--yes"])
        with tempfile.TemporaryDirectory() as directory:
            platform_state.write(manifest, Path(directory))
            body = Path(directory) / "notes.md"
            _ = body.write_text(text, encoding="utf-8")
            assets = [f"{directory}/platform.json", f"{directory}/images.env"]
            options = ["--draft", "--target", sha, "--title", tag, "--notes-file", str(body)]
            _ = self.execute(["gh", "release", "create", tag, *assets, *target, *options])
        _ = self.execute(["gh", "release", "edit", tag, *target, "--draft=false", "--latest"])

    def digest(self, component: str) -> str | None:
        try:
            command = ["docker", "buildx", "imagetools", "inspect", moving(component), "--format", "{{.Manifest.Digest}}"]
            return self.execute(command).strip()
        except subprocess.CalledProcessError:
            return None

    def move_tags(self, manifest: Manifest) -> None:
        moved: list[str] = []
        for component in COMPONENTS:
            wanted = manifest["images"][component]["digest"]
            try:
                if self.digest(component) != wanted:
                    _ = self.execute(["docker", "buildx", "imagetools", "create", "--tag", moving(component), pinned(manifest, component)])
                failed = self.digest(component) != wanted
            except subprocess.CalledProcessError:
                failed = True
            if failed:
                message = (
                    f"The tag platform of {component} could not be moved. {tag_of(manifest['state'])} is published; "
                    f"these images already carry it: {', '.join(moved) or 'none'}. Start the workflow again for the same commit."
                )
                raise PromotionError(message)
            moved.append(component)
        self.report(f"The tag `platform` points at {tag_of(manifest['state'])} for {', '.join(moved)}.\n")

    def promote(self, commit: str, *, dry_run: bool) -> None:
        sha = self.tested_commit(commit)
        newest = self.newest()
        resumed = newest is not None and newest["target_commitish"] == sha
        previous = self.manifest(newest["tag_name"]) if newest else None
        manifest = previous if resumed and previous else self.next_state(sha, newest)
        tag = tag_of(manifest["state"])
        text = notes(manifest, previous, self.repository)
        self.report(f"# {tag}{' (dry run)' if dry_run else ''}\n\nCommit {sha}\n")
        self.report(f"```json\n{json.dumps(manifest, indent=2)}\n```\n")
        self.report("| Tag | From | To |\n| --- | --- | --- |")
        for component in COMPONENTS:
            self.report(f"| {moving(component)} | {self.digest(component) or 'none'} | {manifest['images'][component]['digest']} |")
        self.report("")
        if resumed:
            self.report(f"{tag} is already published. Only its tags are completed.\n")
        else:
            self.report(text)
        if dry_run:
            return
        if not resumed:
            self.publish(manifest, sha, text)
        self.move_tags(manifest)

    def adopt(self, root: Path) -> None:
        """Make the newest state the previous one of the compatibility test and the default of the platform Compose file."""
        newest = self.newest()
        if newest is None:
            message = "no platform state is published"
            raise PromotionError(message)
        manifest = self.manifest(newest["tag_name"])
        _ = (root / "tests/previous.env").write_text(platform_state.environment(manifest), encoding="utf-8")
        compose = root / "compose/compose.platform.yaml"
        _, _, services = compose.read_text(encoding="utf-8").partition("\n")
        for component in COMPONENTS:
            default = rf"(:-{re.escape(moving(component))})(?:@sha256:[0-9a-f]{{64}})?\}}"
            services = re.sub(default, rf"\g<1>@{manifest['images'][component]['digest']}}}", services)
        headline = f"# The images of {newest['tag_name']}, see docs/platform-states.md."
        _ = compose.write_text(f"{headline}\n{services}", encoding="utf-8")
        settings = root / platform_state.SETTINGS
        text = settings.read_text(encoding="utf-8")
        _ = settings.write_text(text.replace('"stop": true', '"stop": false'), encoding="utf-8")
        self.report(newest["tag_name"])


def summarize(text: str) -> None:
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as file:
            _ = file.write(f"{text}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    promote = commands.add_parser("promote", help="publish a state and move the image tags")
    _ = promote.add_argument("commit", help="the commit whose edge versions become the state")
    _ = promote.add_argument("--publish", action="store_true", help="act instead of showing what would happen")
    _ = commands.add_parser("adopt", help="write the newest state into this checkout and print its name")
    link = commands.add_parser("link", help="link the filled pull request form that adopts a state")
    _ = link.add_argument("state", help="the name of the state, such as platform-1")
    arguments = parser.parse_args()
    command = cast("str", arguments.command)
    if command == "link":
        summarize(proposal(os.environ["GITHUB_REPOSITORY"], cast("str", arguments.state)))
        return
    adopting = command == "adopt"
    promotion = Promotion(os.environ["GITHUB_REPOSITORY"], platform_state.run, print if adopting else summarize)
    try:
        if adopting:
            promotion.adopt(platform_state.ROOT)
        else:
            promotion.promote(cast("str", arguments.commit), dry_run=not cast("bool", arguments.publish))
    except PromotionError as error:
        print(f"::error::{error}", file=sys.stderr)
        sys.exit(REFUSED)


if __name__ == "__main__":
    main()
