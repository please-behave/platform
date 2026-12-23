"""Print the synthetic facts that the compatibility test stores in the previous ledger."""

import json
import sys
from datetime import UTC, datetime

OWNER = {"platform": "github", "host": "git.example.org", "owner": "team"}
REPOSITORY = "git.example.org/team/compatibility-example"
VIEWER = 12345
POLICY = {"source": REPOSITORY, "path": ".", "ref": "refs/heads/main"}
# The assignment makes the ledger keep evaluated requirements, which its migrations have to carry over.
DOCUMENT = {
    "kind": "please-behave/policy",
    "format": 2,
    "version": "1.0",
    "classes": {"everyone": {"type": "all"}},
    "assignments": [
        {
            "rule_set": {"source": REPOSITORY, "path": ".", "id": "conventions"},
            "classes": ["everyone"],
            "stages": [{"date": "2026-01-01", "minimum_version": "1.0"}],
        }
    ],
}


def sync() -> dict[str, object]:
    """Give the viewer access to the repository and the administration of its owner."""
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    access = {"coverage": "all", "read_at": now, "users": [{"id": VIEWER, "permission": "admin", "administrator": True}]}
    entry = {
        "name": "compatibility-example",
        "default_branch": "main",
        "archived": False,
        "fork": False,
        "last_activity_at": None,
        "access": access,
    }
    return {
        "sender": "example-collector",
        "platform": OWNER["platform"],
        "host": OWNER["host"],
        "scope": f"{OWNER['owner']}/*",
        "completed_at": now,
        "heads": [],
        "inventory": [entry],
        "owner_administrators": {"coverage": "known", "read_at": now, "users": [VIEWER]},
    }


def policy(commit: str) -> dict[str, object]:
    """Register the policy as the gateway does."""
    entry = {"source": REPOSITORY, "path": POLICY["path"], "commit": commit, "version": DOCUMENT["version"], "document": DOCUMENT}
    return {"sender": REPOSITORY, "ref": POLICY["ref"], "policies": [entry]}


def binding() -> dict[str, object]:
    """Bind the policy to the owner as the cockpit does."""
    return {"sender": "cockpit", "owner": OWNER, "policy": POLICY, "actor": str(VIEWER), "actor_name": "Example Viewer"}


def main() -> None:
    """Print the fact that the first argument names."""
    kind, *arguments = sys.argv[1:]
    facts = {"sync": sync, "policy": lambda: policy(*arguments), "binding": binding}
    print(json.dumps(facts[kind]()))


if __name__ == "__main__":
    main()
