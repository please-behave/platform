"""Write platform.json and images.env for the edge versions of this repository."""

import argparse
import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict, cast

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = "compose/compose.edge.yaml"
SETTINGS = "state/settings.json"
COMPONENTS = ("ledger", "gateway", "github-collector", "cockpit")
CONTRACTS = {
    "gateway-ingest": ("gateway", "ingest"),
    "ledger-ingest": ("ledger", "ingest"),
    "ledger-read": ("ledger", "read"),
}

Run = Callable[[list[str]], str]


class Image(TypedDict):
    version: str
    digest: str


CliRange = TypedDict("CliRange", {"from": str, "to": str})


class Settings(TypedDict):
    cli: CliRange
    stop: bool


class Manifest(TypedDict):
    state: int
    images: dict[str, Image]
    cli: CliRange
    contracts: dict[str, int]
    postgres: int
    ledger_migration: str
    stop: bool


def run(command: list[str]) -> str:
    return subprocess.run(command, capture_output=True, check=True, text=True).stdout


def find(pattern: str, text: str, what: str) -> re.Match[str]:
    match = re.search(pattern, text, re.MULTILINE)
    if match is None:
        message = f"cannot find {what}"
        raise ValueError(message)
    return match


def image_of(component: str, compose: str) -> Image:
    pattern = rf"ghcr\.io/please-behave/{component}:v(\d+\.\d+\.\d+)@(sha256:[0-9a-f]{{64}})"
    match = find(pattern, compose, f"the pinned image of {component}")
    return {"version": match[1], "digest": match[2]}


def released(component: str, version: str, path: str) -> str:
    return f"repos/please-behave/{component}/contents/{path}?ref=v{version}"


def contract_version(images: dict[str, Image], component: str, api: str, execute: Run) -> int:
    path = released(component, images[component]["version"], f"why/contracts/{api}/api.yaml")
    index = execute(["gh", "api", "-H", "Accept: application/vnd.github.raw", path])
    return int(find(r"^version: (\d+)$", index, f"the version of the {api} API of {component}")[1])


def last_migration(images: dict[str, Image], execute: Run) -> str:
    path = released("ledger", images["ledger"]["version"], "migrations")
    names = execute(["gh", "api", path, "--jq", ".[].name"])
    migrations = cast("list[str]", re.findall(r"^\d{14}(?=_.*\.sql$)", names, re.MULTILINE))
    return find(r"\d+", max(migrations, default=""), "the migrations of the ledger")[0]


def build(state: int, compose: str, settings: str, execute: Run) -> Manifest:
    images = {component: image_of(component, compose) for component in COMPONENTS}
    chosen = cast("Settings", json.loads(settings))
    return {
        "state": state,
        "images": images,
        "cli": chosen["cli"],
        "contracts": {name: contract_version(images, component, api, execute) for name, (component, api) in CONTRACTS.items()},
        "postgres": int(find(r"library/postgres:(\d+)", compose, "the PostgreSQL image")[1]),
        "ledger_migration": last_migration(images, execute),
        "stop": chosen["stop"],
    }


def reference(component: str, image: Image) -> str:
    return f"ghcr.io/please-behave/{component}:v{image['version']}@{image['digest']}"


def variable(component: str) -> str:
    return f"{component.upper().replace('-', '_')}_IMAGE"


def environment(manifest: Manifest) -> str:
    return "".join(f"{variable(component)}={reference(component, image)}\n" for component, image in manifest["images"].items())


def write(manifest: Manifest, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    _ = (directory / "platform.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    _ = (directory / "images.env").write_text(environment(manifest), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("state", type=int, help="the number of the state")
    _ = parser.add_argument("directory", type=Path, help="where to write both files")
    arguments = parser.parse_args()
    compose = (ROOT / COMPOSE).read_text(encoding="utf-8")
    settings = (ROOT / SETTINGS).read_text(encoding="utf-8")
    write(build(cast("int", arguments.state), compose, settings, run), cast("Path", arguments.directory))


if __name__ == "__main__":
    main()
