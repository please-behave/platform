"""Check collector, ledger and cockpit against a stand-in for GitHub: sync, visibility, sign-in and a rename.

python3 tests/github.py TARGET
TARGET is a platform.json. The stand-in needs port 443 of this machine, or the one in GITHUB_STAND_IN_PORT.
"""

import http.client
import sys
import tempfile

from browser import Browser
from fake_github import COMMIT, Repository, World, github
from stack import Images, Stack, TestedVersionsError, expect, load, run, step, wait_for

OWNER = "example-team"
ADMINISTRATOR, READER, STRANGER = 101, 102, 103


# @verifies REQ-0003
def check(images: Images) -> None:
    """Run the whole test."""
    shop = Repository(1, "shop", {ADMINISTRATOR: "admin", READER: "pull"})
    secret = Repository(2, "secret", {ADMINISTRATOR: "admin"})
    world = World(OWNER, [shop, secret], {ADMINISTRATOR: "ada", READER: "rita", STRANGER: "sam"}, [ADMINISTRATOR])
    name = f"github.com/{OWNER}"
    with tempfile.TemporaryDirectory() as directory, Stack(images, github(world, directory)) as stack:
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
