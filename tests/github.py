"""Check collector, ledger and cockpit against a stand-in for GitHub: sync, visibility, sign-in and a rename.

python3 tests/github.py TARGET
TARGET is a platform.json. The stand-in needs port 443 of this machine.
"""

import http.client
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import TypedDict, cast
from urllib.parse import parse_qs, urlsplit

from fake_github import COMMIT, HOSTS, OWNER, Repository, World, serve
from stack import Answer, Images, Stack, TestedVersionsError, load, run, send, step, wait_for

ADMINISTRATOR, READER, STRANGER = 101, 102, 103
HTTPS = 443


class Head(TypedDict):
    """The observed default branch."""

    commit: str


class Entry(TypedDict, total=False):
    """The part of a repository in the overview that the test reads."""

    repository: str
    head: Head | None
    viewer_administers: bool
    viewer_permission: str | None
    ownership_file: str | None


class Browser:
    """A person who signs in at the cockpit with their GitHub account."""

    def __init__(self, cockpit: str, user: int) -> None:
        """Follow the redirects of the sign-in as a browser does."""
        self.cockpit: str = cockpit
        self.cookies: dict[str, str] = {}
        begin = self._get("/sign-in/github")
        target = urlsplit(dict(begin.headers).get("location", ""))
        if begin.status != http.client.SEE_OTHER or f"{target.netloc}{target.path}" != "github.com/login/oauth/authorize":
            message = f"The cockpit did not send the person to GitHub: {begin.status}"
            raise TestedVersionsError(message)
        state = parse_qs(target.query)["state"][0]
        self.status: int = self._get(f"/sign-in/callback?code={user}&state={state}").status

    def _get(self, path: str) -> Answer:
        header = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        answer = send(f"{self.cockpit}{path}", headers={"Cookie": header} if header else {})
        for name, value in answer.headers:
            if name.lower() == "set-cookie":
                key, _, content = value.partition(";")[0].partition("=")
                self.cookies[key] = content
        return answer

    def repositories(self) -> dict[str, Entry]:
        """Return the overview by repository name."""
        answer = self._get("/v1/repositories/overview")
        if answer.status != http.client.OK:
            message = f"The cockpit answered the overview with {answer.status}: {answer.body[:300]!r}"
            raise TestedVersionsError(message)
        entries = cast("dict[str, list[Entry]]", answer.json())["repositories"]
        return {entry.get("repository", ""): entry for entry in entries}


def expect(what: str, found: object, expected: object) -> None:
    """Compare one fact."""
    if found != expected:
        message = f"{what}: expected {expected!r}, got {found!r}"
        raise TestedVersionsError(message)


def trusting(authority: Path) -> str:
    """Point the services that talk to GitHub at the stand-in."""
    names = "\n".join(f'      - "{host}:host-gateway"' for host in HOSTS)
    service = f"""
    extra_hosts:
{names}
    configs:
      - source: authority
        target: /authority.pem
    environment:
      SSL_CERT_FILE: /authority.pem
"""
    collector = '      GITHUB_COLLECTOR_INTERVAL_SECONDS: "2"\n      GITHUB_COLLECTOR_ACCESS_INTERVAL_SECONDS: "2"\n'
    certificate = textwrap.indent(authority.read_text(encoding="utf-8"), " " * 6)
    configs = f"configs:\n  authority:\n    content: |\n{certificate}"
    return f"{configs}\nservices:\n  cockpit:{service}  github-collector:{service}{collector}"


def check(images: Images) -> None:
    """Run the whole test."""
    shop = Repository(1, "shop", {ADMINISTRATOR: "admin", READER: "pull"})
    secret = Repository(2, "secret", {ADMINISTRATOR: "admin"})
    world = World([shop, secret], {ADMINISTRATOR: "ada", READER: "rita", STRANGER: "sam"}, [ADMINISTRATOR])
    name = f"github.com/{OWNER}"
    with tempfile.TemporaryDirectory() as directory, Stack(images, trusting(serve(world, Path(directory), HTTPS))) as stack:
        step("Start all services and wait for the first sync")
        if not stack.up():
            message = "docker compose up failed"
            raise TestedVersionsError(message)
        stack.check_images(images)
        wait_for("the ledger is ready", stack.ledger_ready)
        wait_for("the ledger holds both repositories", lambda: stack.query("select count(*) from repository_inventory") == "2")

        step("Sign in as an administrator, a reader and a stranger")
        administrator = Browser(stack.cockpit, ADMINISTRATOR)
        expect("The administrator signs in", administrator.status, http.client.SEE_OTHER)
        entries = administrator.repositories()
        expect("The administrator sees", sorted(entries), [f"{name}/secret", f"{name}/shop"])
        seen = entries[f"{name}/shop"]
        expect("The head of the default branch", (seen.get("head") or {}).get("commit"), COMMIT)
        expect("The permission of the administrator", (seen.get("viewer_administers"), seen.get("viewer_permission")), (True, "admin"))
        expect("The CODEOWNERS file", seen.get("ownership_file"), ".github/CODEOWNERS")
        reader = Browser(stack.cockpit, READER)
        expect("The reader sees", sorted(reader.repositories()), [f"{name}/shop"])
        expect("The stranger is turned away", Browser(stack.cockpit, STRANGER).status, http.client.FORBIDDEN)

        step("Rename a repository")
        shop.name = "store"
        wait_for("the reader sees the repository under its new name only", lambda: sorted(reader.repositories()) == [f"{name}/store"])
        expect("The administrator sees", sorted(administrator.repositories()), [f"{name}/secret", f"{name}/store"])
        expect("Requests that the stand-in does not know", world.unknown, [])


if __name__ == "__main__":
    run(lambda: check(load(sys.argv[1])))
