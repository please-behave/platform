"""Print the component versions that a test should run, with the fields of a platform.json.

versions.py edge     the images of compose.edge.yaml
versions.py newest   the newest releases of the components
"""

import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict

EDGE = Path(__file__).resolve().parents[2] / "compose/compose.edge.yaml"
COMPONENTS = ("ledger", "gateway", "github-collector", "cockpit")

type Run = Callable[[list[str]], str]


class Image(TypedDict):
    version: str
    digest: str


def run(command: list[str]) -> str:
    return subprocess.run(command, capture_output=True, check=True, text=True).stdout.strip()


def matching(pattern: str, text: str, what: str) -> re.Match[str]:
    match = re.search(pattern, text)
    if match is None:
        message = f"cannot read {what} from {text[:200]!r}"
        raise ValueError(message)
    return match


def edge(component: str, compose: str) -> Image:
    pattern = rf"ghcr\.io/please-behave/{component}:v(\d+\.\d+\.\d+)@(sha256:[0-9a-f]{{64}})"
    match = matching(pattern, compose, f"the image of {component}")
    return {"version": match[1], "digest": match[2]}


def newest(component: str, execute: Run) -> Image:
    tag = execute(["gh", "api", f"repos/please-behave/{component}/releases/latest", "--jq", ".tag_name"])
    version = matching(r"^v(\d+\.\d+\.\d+)$", tag, f"the newest release of {component}")[1]
    image = f"ghcr.io/please-behave/{component}:{tag}"
    digest = execute(["docker", "buildx", "imagetools", "inspect", image, "--format", "{{.Manifest.Digest}}"])
    return {"version": version, "digest": matching(r"^sha256:[0-9a-f]{64}$", digest, f"the digest of {image}")[0]}


def main() -> None:
    if sys.argv[1:] == ["edge"]:
        compose = EDGE.read_text(encoding="utf-8")
        images = {component: edge(component, compose) for component in COMPONENTS}
    elif sys.argv[1:] == ["newest"]:
        images = {component: newest(component, run) for component in COMPONENTS}
    else:
        sys.exit(__doc__)
    print(json.dumps({"images": images}))


if __name__ == "__main__":
    main()
