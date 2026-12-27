"""Let the real command line tool deliver everything it can, also while the ledger is away.

python3 tests/cli.py TARGET PROGRAM
TARGET is a platform.json, PROGRAM the `please` executable to test. Runs in a GitHub workflow with `id-token: write`.
"""

import sys
import tempfile
from pathlib import Path

from project import IDENTITY, Project
from stack import Images, Stack, TestedVersionsError, expect, load, run, step, wait_for

CHECKS = "select count(*) from attestations where 'check' = any(execution_points)"


# @verifies REQ-0003
def check(images: Images, program: str) -> None:
    """Run the whole test."""
    with tempfile.TemporaryDirectory() as directory, Stack(images, IDENTITY) as stack:
        step("Start the gateway and the ledger")
        if not stack.up("gateway", "ledger"):
            message = "docker compose up failed"
            raise TestedVersionsError(message)
        wait_for("the ledger is ready", stack.ledger_ready)
        wait_for("the gateway is ready", stack.gateway_ready)
        project = Project(Path(directory), program, stack.gateway)
        print(project.please("--version"), flush=True)

        step("Commit and push: hook reports, the commit link and the push arrive")
        commit = project.push()
        # The report and the link follow the hook, so the program does not wait for them.
        for what, statement in {
            "the report of the push": "select commit_sha from attestations",
            "the commit link": "select commit_sha from commit_links",
            "the push": "select commit_sha from push_commits",
        }.items():
            wait_for(f"{what} is in the ledger", lambda s=statement: commit in stack.query(s).split())

        step("Report from a workflow")
        project.check()
        expect("Reports of the workflow in the ledger", stack.query(CHECKS), "1")

        step("Register the rule, the Rule Set, the target and the policy, twice")
        print(project.register(), flush=True)
        print(project.register(), flush=True)

        step("Record a release and a deployment")
        project.record()

        step("Report while the ledger is away")
        _ = stack.compose("stop", "ledger")
        project.check()
        _ = stack.compose("start", "ledger")
        wait_for("the held report is in the ledger", lambda: stack.ledger_ready() and stack.query(CHECKS) == "2")


if __name__ == "__main__":
    run(lambda: check(load(sys.argv[1]), sys.argv[2]))
