"""The published versions of the components."""

import re
import subprocess
from collections.abc import Callable
from typing import TypedDict, cast

COMPONENTS = ("ledger", "gateway", "github-collector", "cockpit")
REGISTRY = "ghcr.io/please-behave"

type Run = Callable[[list[str]], str]
type Number = tuple[int, int, int]


class Image(TypedDict):
    version: str
    digest: str


type Images = dict[str, Image]


class RefusedError(Exception):
    """The release cannot go on; the message tells the maintainer why."""


def run(command: list[str]) -> str:
    return subprocess.run(command, capture_output=True, check=True, text=True).stdout.strip()


def number(version: str) -> Number:
    match = re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version)
    if match is None:
        message = f"{version!r} is no version such as 1.2.3"
        raise RefusedError(message)
    return int(match[1]), int(match[2]), int(match[3])


def digest_of(image: str, execute: Run) -> str | None:
    """Return the digest behind a tag, or nothing when the registry does not know the tag."""
    try:
        found = execute(["docker", "buildx", "imagetools", "inspect", image, "--format", "{{.Manifest.Digest}}"])
    except subprocess.CalledProcessError as error:
        # Any other failure, such as an unreachable registry, must not look like a missing tag.
        if "not found" in cast("str", error.stderr):
            return None
        raise
    if re.fullmatch(r"sha256:[0-9a-f]{64}", found) is None:
        message = f"The registry answered {found[:100]!r} for {image}"
        raise RefusedError(message)
    return found


def released(component: str, version: str, execute: Run) -> Image:
    _ = number(version)
    digest = digest_of(f"{REGISTRY}/{component}:v{version}", execute)
    if digest is None:
        message = f"{component} {version} has no image"
        raise RefusedError(message)
    return {"version": version, "digest": digest}


def newest(component: str, execute: Run) -> Image:
    tag = execute(["gh", "api", f"repos/please-behave/{component}/releases/latest", "--jq", ".tag_name"])
    return released(component, tag.removeprefix("v"), execute)


def choose(named: str, execute: Run) -> Images:
    """Return the newest releases, except for components that `named` sets, such as `ledger=4.9.0 cockpit=1.2.0`."""
    choices = [choice.partition("=") for choice in named.split()]
    chosen = {name: version for name, _, version in choices}
    unknown = sorted(chosen.keys() - set(COMPONENTS))
    if unknown:
        message = f"Unknown component {', '.join(unknown)}, the components are {', '.join(COMPONENTS)}"
        raise RefusedError(message)
    return {name: released(name, chosen[name], execute) if name in chosen else newest(name, execute) for name in COMPONENTS}


def pinned(compose: str) -> Images:
    """Return the images that a Compose file names by component version."""
    images: Images = {}
    for component in COMPONENTS:
        match = re.search(rf"{re.escape(REGISTRY)}/{component}:v(\d+\.\d+\.\d+)@(sha256:[0-9a-f]{{64}})", compose)
        if match is None:
            message = f"The Compose file does not pin the image of {component}"
            raise RefusedError(message)
        images[component] = {"version": match[1], "digest": match[2]}
    return images
