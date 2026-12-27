"""Check the Compose files without starting anything.

python3 tests/configuration.py
"""

import re
import subprocess
from pathlib import Path

from stack import EDGE, ROOT, SETTINGS, TestedVersionsError, expect, run

PLATFORM = ROOT / "compose/compose.platform.yaml"
IMAGE_LINE = re.compile(r"^ +image: .*$", re.MULTILINE)
PINNED = re.compile(r"@sha256:[0-9a-f]{64}$")
PLATFORM_VERSION = re.compile(r"ghcr\.io/please-behave/[a-z-]+:(\d+\.\d+\.\d+)-platform\b")


def installation(file: Path) -> str:
    """Return the file without its headline and images."""
    return IMAGE_LINE.sub("", file.read_text(encoding="utf-8").partition("\n")[2])


# @verifies REQ-0002: both files are valid and describe the same installation, edge pins every image, platform names one version
def check() -> None:
    """Compare both files."""
    for file in (EDGE, PLATFORM):
        command = ["docker", "compose", "--env-file", str(SETTINGS), "--profile", "collector", "-f", str(file), "config", "--quiet"]
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        if done.returncode != 0:
            message = f"{file.name} is not valid: {done.stderr}"
            raise TestedVersionsError(message)
    if installation(EDGE) != installation(PLATFORM):
        message = "The Compose files differ in more than their first line and their images"
        raise TestedVersionsError(message)
    images = [match[0] for match in IMAGE_LINE.finditer(EDGE.read_text(encoding="utf-8"))]
    expect("Images of edge without a digest", [image for image in images if not PINNED.search(image)], [])
    # Dependabot leaves unchanged images behind, Renovate raises all four. This repository uses Renovate.
    versions = {match[1] for match in PLATFORM_VERSION.finditer(PLATFORM.read_text(encoding="utf-8"))}
    expect("Platform versions in one file", len(versions), 1)
    print("The Compose files are valid and differ only in their images", flush=True)


if __name__ == "__main__":
    run(check)
