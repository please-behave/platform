"""Read the example repository through the cockpit and check that commits and the bound policy are there.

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

from facts import DOCUMENT, OWNER, POLICY, REPOSITORY, VIEWER

if TYPE_CHECKING:
    from http.client import HTTPResponse

COOKIE = "__Host-cockpit-session"
SESSION = f"{VIEWER}:Example Viewer"
BLOCK = 16
ATTEMPTS = 30
REDUCTION = 0xE1 << 120


class Attestation(TypedDict, total=False):
    """The part of an attestation summary that the test reads."""

    commit: str


class Registration(TypedDict):
    """The part of a registered state that the test reads."""

    registration: str


class Binding(TypedDict):
    """The part of a policy binding that the test reads."""

    policy: dict[str, str]
    registration: Registration | None


class Bindings(TypedDict):
    """The bindings of one owner."""

    bindings: list[Binding]


class Policy(TypedDict):
    """The part of a registered policy that the test reads."""

    document: dict[str, object]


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
    value = f"{int(time.time()) + 600}:{SESSION}".encode()
    sealed = nonce + seal(cookie_key[32:], nonce, value, COOKIE.encode())
    return f"{COOKIE}={base64.b64encode(sealed).decode()}"


class Cockpit:
    """A signed-in browser."""

    def __init__(self, address: str, cookie_key: bytes) -> None:
        """Sign in at the cockpit."""
        self.address: str = address
        self.cookie: str = session(cookie_key)

    def read(self, path: str, query: dict[str, str]) -> object:
        """Return the JSON body of a read, waiting for a cockpit that has just started."""
        headers = {"Cookie": self.cookie, "Cache-Control": "no-cache"}
        request = Request(f"{self.address}{path}?{urlencode(query)}", headers=headers)
        reason: OSError | None = None
        for _ in range(ATTEMPTS):
            try:
                with cast("HTTPResponse", build_opener(ProxyHandler({})).open(request, timeout=10)) as response:
                    return cast("object", json.load(response))
            except OSError as error:
                reason = error
                time.sleep(1)
        sys.exit(f"The cockpit does not serve {path}: {reason}")

    def missing_commits(self, expected: list[str]) -> list[str]:
        """Return the commits for which the cockpit serves no report."""
        attestations = cast("list[Attestation]", self.read("/v1/attestations", {"repository": REPOSITORY}))
        served = {attestation.get("commit") for attestation in attestations}
        return [commit for commit in expected if commit not in served]

    def bound_policy(self) -> dict[str, object] | None:
        """Return the document of the policy that is bound to the owner."""
        bindings = cast("Bindings", self.read("/v1/policy-bindings", OWNER))["bindings"]
        for binding in bindings:
            if binding["policy"] == POLICY and binding["registration"] is not None:
                query = {**POLICY, "registration": binding["registration"]["registration"]}
                return cast("Policy", self.read("/v1/policy-registrations/detail", query))["document"]
        return None


def main() -> None:
    """Compare what the cockpit serves with what was stored."""
    address, environment, *expected = sys.argv[1:]
    settings = dict(line.split("=", 1) for line in Path(environment).read_text(encoding="utf-8").splitlines() if "=" in line)
    cockpit = Cockpit(address, bytes.fromhex(settings["COCKPIT_COOKIE_KEY"]))
    missing = cockpit.missing_commits(expected)
    if missing:
        sys.exit(f"The cockpit does not serve the reports of {missing}")
    if cockpit.bound_policy() != DOCUMENT:
        sys.exit("The cockpit does not serve the bound policy as it was registered")


if __name__ == "__main__":
    main()
