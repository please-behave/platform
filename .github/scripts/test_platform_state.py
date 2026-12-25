import json
import tempfile
import unittest
from pathlib import Path
from typing import cast

import platform_state
from schema_check import violations

COMPOSE = (platform_state.ROOT / platform_state.COMPOSE).read_text(encoding="utf-8")
SETTINGS = (platform_state.ROOT / platform_state.SETTINGS).read_text(encoding="utf-8")
SCHEMA = cast("dict[str, object]", json.loads((platform_state.ROOT / "state/platform.schema.json").read_text(encoding="utf-8")))
MIGRATIONS = "20261121000000_create_attestations.sql\n20261229000000_drop_tables.sql\n20261228000005_add_state.sql\ncontracting.txt\n"


def github(command: list[str]) -> str:
    """Answer like the released component repositories."""
    path = next(argument for argument in command if argument.startswith("repos/"))
    if "/contents/migrations?" in path:
        return MIGRATIONS
    version = 11 if "/read/" in path else 3
    return f"id: API-0001\nname: Example\nversion: {version}\ncontracts:\n"


def edge_state() -> platform_state.Manifest:
    return platform_state.build(1, COMPOSE, SETTINGS, github)


class ManifestTest(unittest.TestCase):
    # @verifies REQ-0001: The manifest of the edge versions conforms to its schema and names versions, contracts and migration.
    def test_edge_versions_give_a_valid_manifest(self) -> None:
        manifest = edge_state()
        self.assertEqual(violations(manifest, SCHEMA, SCHEMA), [])
        self.assertEqual(manifest["contracts"], {"gateway-ingest": 3, "ledger-ingest": 3, "ledger-read": 11})
        self.assertEqual(manifest["ledger_migration"], "20261229000000")
        for image in manifest["images"].values():
            self.assertIn(f":v{image['version']}@{image['digest']}", COMPOSE)

    def test_contracts_are_read_at_the_released_version(self) -> None:
        paths: list[str] = []

        def record(command: list[str]) -> str:
            paths.append(" ".join(command))
            return github(command)

        manifest = platform_state.build(1, COMPOSE, SETTINGS, record)
        ledger = manifest["images"]["ledger"]["version"]
        self.assertTrue(any(f"ledger/contents/why/contracts/read/api.yaml?ref=v{ledger}" in path for path in paths))

    def test_schema_rejects_incomplete_and_unknown_fields(self) -> None:
        broken: dict[str, object] = {**edge_state()}
        del broken["stop"]
        broken["note"] = "x"
        broken["postgres"] = "19"
        found = violations(broken, SCHEMA, SCHEMA)
        self.assertEqual(found, ["$.stop is missing", "$.note is unknown", "$.postgres is no integer"])

    def test_an_image_without_digest_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "pinned image of ledger"):
            _ = platform_state.build(1, COMPOSE.replace("@sha256:", "#"), SETTINGS, github)

    # @verifies REQ-0001: images.env sets the pinned images under the variables of the platform Compose file.
    def test_environment_sets_the_variables_of_the_platform_file(self) -> None:
        platform = (platform_state.ROOT / "compose/compose.platform.yaml").read_text(encoding="utf-8")
        manifest = edge_state()
        with tempfile.TemporaryDirectory() as directory:
            platform_state.write(manifest, Path(directory))
            written = cast("object", json.loads((Path(directory) / "platform.json").read_text(encoding="utf-8")))
            lines = (Path(directory) / "images.env").read_text(encoding="utf-8").splitlines()
        self.assertEqual(written, manifest)
        self.assertEqual(len(lines), len(platform_state.COMPONENTS))
        for line in lines:
            name, image = line.split("=", 1)
            self.assertIn(f"${{{name}:-", platform)
            self.assertRegex(image, r"@sha256:[0-9a-f]{64}$")


if __name__ == "__main__":
    _ = unittest.main()
