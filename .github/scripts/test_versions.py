import subprocess
import unittest

from versions import RefusedError, choose, digest_of, pinned

DIGEST = "sha256:" + "a" * 64


def execute(command: list[str]) -> str:
    return "v2.0.1" if command[0] == "gh" else DIGEST


class Versions(unittest.TestCase):
    def test_edge_names_each_image_by_version_and_digest(self) -> None:
        names = ("ledger", "gateway", "github-collector", "cockpit")
        compose = "\n".join(f"image: ghcr.io/please-behave/{name}:v1.2.{number}@{DIGEST}" for number, name in enumerate(names))
        self.assertEqual(pinned(compose)["gateway"], {"version": "1.2.1", "digest": DIGEST})
        with self.assertRaises(RefusedError):
            _ = pinned(compose.replace("cockpit:v", "cockpit:"))

    def test_a_named_version_replaces_the_newest_one(self) -> None:
        chosen = choose("ledger=1.9.0", execute)
        self.assertEqual({name: image["version"] for name, image in chosen.items()}["ledger"], "1.9.0")
        self.assertEqual(chosen["cockpit"]["version"], "2.0.1")

    def test_a_wrong_choice_is_refused(self) -> None:
        for named in ("leger=1.0.0", "ledger", "ledger=v1.0.0", "ledger=1.0"):
            with self.subTest(named), self.assertRaises(RefusedError):
                _ = choose(named, execute)

    def test_only_a_missing_tag_counts_as_missing(self) -> None:
        def failing(text: str) -> str:
            raise subprocess.CalledProcessError(1, "docker", stderr=text)

        self.assertIsNone(digest_of("image", lambda _: failing("ERROR: image: not found")))
        with self.assertRaises(subprocess.CalledProcessError):
            _ = digest_of("image", lambda _: failing("i/o timeout"))


if __name__ == "__main__":
    _ = unittest.main()
