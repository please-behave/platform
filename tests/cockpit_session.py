"""Read the attestations of the example repository through the cockpit and check that commits are among them.

The session cookie is built from the synthetic cookie key, so the test needs no sign-in at GitHub. It has the
format of `PrivateCookieJar`: AES-256-GCM under the second half of the key, with the cookie name as context.
"""

import base64
import json
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

if TYPE_CHECKING:
    from http.client import HTTPResponse

COOKIE = "__Host-cockpit-session"
VIEWER = "12345:Example Viewer"
REPOSITORY = "git.example.org/team/compatibility-example"
BLOCK = 16
ATTEMPTS = 30
REDUCTION = 0xE1 << 120


class Attestation(TypedDict, total=False):
    """The part of an attestation summary that the test reads."""

    commit: str


def openssl(cipher: str, key: bytes, data: bytes, *options: str) -> bytes:
    """Encrypt with the openssl executable."""
    command = ["openssl", "enc", f"-{cipher}", "-K", key.hex(), *options]
    return subprocess.run(command, input=data, capture_output=True, check=True).stdout


def multiply(left: int, right: int) -> int:
    """Multiply in the field of GCM."""
    product = 0
    for bit in range(127, -1, -1):
        if right >> bit & 1:
            product ^= left
        left = left >> 1 ^ (REDUCTION if left & 1 else 0)
    return product


def padded(data: bytes) -> bytes:
    """Fill the last block with zeros."""
    return data + bytes(-len(data) % BLOCK)


def seal(key: bytes, nonce: bytes, plain: bytes, context: bytes) -> bytes:
    """Return the AES-256-GCM ciphertext followed by its tag."""
    cipher = openssl("aes-256-ctr", key, plain, "-iv", (nonce + (2).to_bytes(4)).hex()) if plain else b""
    subkey = int.from_bytes(openssl("aes-256-ecb", key, bytes(BLOCK), "-nopad"))
    lengths = (len(context) * 8).to_bytes(8) + (len(cipher) * 8).to_bytes(8)
    covered = padded(context) + padded(cipher) + lengths
    digest = 0
    for start in range(0, len(covered), BLOCK):
        digest = multiply(digest ^ int.from_bytes(covered[start : start + BLOCK]), subkey)
    mask = openssl("aes-256-ecb", key, nonce + (1).to_bytes(4), "-nopad")
    return cipher + (digest ^ int.from_bytes(mask)).to_bytes(BLOCK)


def session(cookie_key: bytes) -> str:
    """Return a cookie header for a viewer who is signed in for ten minutes."""
    nonce = secrets.token_bytes(12)
    value = f"{int(time.time()) + 600}:{VIEWER}".encode()
    sealed = nonce + seal(cookie_key[32:], nonce, value, COOKIE.encode())
    return f"{COOKIE}={base64.b64encode(sealed).decode()}"


def served_commits(request: Request) -> set[str | None]:
    """Return the commits of the attestations that the cockpit serves."""
    with cast("HTTPResponse", build_opener(ProxyHandler({})).open(request, timeout=10)) as response:
        attestations = cast("list[Attestation]", json.load(response))
    return {attestation.get("commit") for attestation in attestations}


def main() -> None:
    """Compare the commits that the cockpit serves with the expected ones."""
    cockpit, environment, *expected = sys.argv[1:]
    settings = dict(line.split("=", 1) for line in Path(environment).read_text(encoding="utf-8").splitlines() if "=" in line)
    query = urlencode({"repository": REPOSITORY})
    request = Request(
        f"{cockpit}/v1/attestations?{query}",
        headers={"Cookie": session(bytes.fromhex(settings["COCKPIT_COOKIE_KEY"])), "Cache-Control": "no-cache"},
    )
    served: set[str | None] = set()
    for attempt in range(ATTEMPTS):
        try:
            served = served_commits(request)
            break
        except OSError:
            if attempt == ATTEMPTS - 1:
                raise
            time.sleep(1)
    missing = [commit for commit in expected if commit not in served]
    if missing:
        sys.exit(f"The cockpit does not serve the reports of {missing}")


if __name__ == "__main__":
    main()
