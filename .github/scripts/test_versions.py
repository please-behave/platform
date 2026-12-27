import unittest

from versions import edge, newest

DIGEST = "sha256:" + "a" * 64


class Versions(unittest.TestCase):
    def test_edge_reads_the_image_of_the_named_component(self) -> None:
        compose = f"image: ghcr.io/please-behave/gateway:v1.2.3@{DIGEST}\nimage: ghcr.io/please-behave/ledger:v4.5.6@{DIGEST}"
        self.assertEqual(edge("ledger", compose), {"version": "4.5.6", "digest": DIGEST})

    def test_newest_asks_for_the_release_and_the_digest_of_its_image(self) -> None:
        def execute(command: list[str]) -> str:
            return "v2.0.1" if command[0] == "gh" else DIGEST

        self.assertEqual(newest("ledger", execute), {"version": "2.0.1", "digest": DIGEST})

    def test_an_unexpected_answer_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            _ = newest("ledger", lambda _: "")


if __name__ == "__main__":
    _ = unittest.main()
