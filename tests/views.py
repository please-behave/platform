"""Fill a complete installation the normal way and read every view of the cockpit.

python3 tests/views.py TARGET PROGRAM CONTRACTS [OVERRIDE]
TARGET is a platform.json, PROGRAM a `please` executable, CONTRACTS the folder `why/contracts/browser` of the tested
cockpit and OVERRIDE a Compose file with a different PostgreSQL. Runs in a GitHub workflow with `id-token: write`.
"""

import http.client
import re
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast

from browser import Browser
from fake_github import Repository, World, github
from project import IDENTITY, NAME, OWNER, POLICY, RULE, RULE_SET, SOURCE, VERSION, Project
from stack import Images, Stack, TestedVersionsError, expect, load, run, step, wait_for

VIEWER = 101
ROUTE = re.compile(r"GET (/v1/[a-z/{}-]+)")
SCOPE = {"platform": "github", "host": "github.com", "owner": OWNER}


class Reads:
    """The reads of the cockpit, with the text that each answer must contain."""

    def __init__(self, browser: Browser, commit: str) -> None:
        """Prepare the parameters."""
        self.browser: Browser = browser
        today = datetime.now(UTC).date()
        rule = {f"rule_{name}": value for name, value in RULE.items()}
        rule_set = {f"rule_set_{name}": value for name, value in RULE_SET.items()}
        moments = {"from": f"{today - timedelta(days=1)}T00:00:00Z", "to": f"{today + timedelta(days=1)}T00:00:00Z"}
        days = {"from": str(today - timedelta(days=1)), "to": str(today)}
        period = {"all": "true", **days}
        repository = {"repository": SOURCE}
        at_commit = {**repository, "commit": commit}
        self.reads: dict[str, tuple[dict[str, str], str]] = {
            "/v1/attestations": ({}, commit),
            "/v1/attestations/count": (moments, "total"),
            "/v1/attestations/newest-by-point": (repository, commit),
            "/v1/commits/detail": (at_commit, commit),
            "/v1/commits/pushes": (at_commit, "refs/heads/main"),
            "/v1/deployments": ({}, SOURCE),
            "/v1/policy-bindings": (SCOPE, SOURCE),
            "/v1/policy-bindings/as-of": ({**SCOPE, "date": str(today)}, "{"),
            "/v1/policy-bindings/summary": (SCOPE, "{"),
            "/v1/policy-registrations": (POLICY, "digest"),
            "/v1/releases": (repository, VERSION),
            "/v1/releases/detail": ({**repository, "version": VERSION}, commit),
            "/v1/releases/latest": ({}, SOURCE),
            "/v1/reports/compliance": (period, "{"),
            "/v1/reports/deployments": (period, "{"),
            "/v1/reports/exemptions": (period, "{"),
            "/v1/reports/hook-coverage": (period, "{"),
            "/v1/reports/hook-friction": (period, "{"),
            "/v1/reports/point-in-time": ({**repository, "date": str(today)}, "{"),
            "/v1/reports/releases": (period, "{"),
            "/v1/reports/rule-effectiveness": (period, RULE["path"]),
            "/v1/reports/rule-set-versions": ({**rule_set, **days}, "{"),
            "/v1/reports/state-changes": (period, "{"),
            "/v1/reports/violations": (period, "{"),
            "/v1/repositories/commit-verdict": (at_commit, "{"),
            "/v1/repositories/completed-rule-sets": ({}, RULE_SET["path"]),
            "/v1/repositories/monitoring-history": (repository, "Example note"),
            "/v1/repositories/overview": ({}, commit),
            "/v1/repositories/policy": (repository, RULE_SET["path"]),
            "/v1/rule-sets": ({}, RULE_SET["path"]),
            "/v1/rule-sets/compliance": (RULE_SET, SOURCE),
            "/v1/rule-sets/detail": (RULE_SET, VERSION),
            "/v1/rules": ({}, RULE["path"]),
            "/v1/rules/detail": (RULE, VERSION),
            "/v1/rules/failures": ({**rule, **days}, "entries"),
            "/v1/rules/usage": (rule, SOURCE),
            "/v1/viewer/access": ({}, "{"),
        }

    def check(self, contracts: Path) -> None:
        """Read everything and name every route that is wrong or that nobody reads."""
        newest = cast("list[dict[str, str]]", self._read("/v1/attestations", {}, ""))[0]["id"]
        self.reads[f"/v1/attestations/{newest}"] = ({}, newest)
        bindings = cast("dict[str, list[dict[str, dict[str, str]]]]", self._read("/v1/policy-bindings", SCOPE, ""))["bindings"]
        registration = {**POLICY, "registration": bindings[0]["registration"]["registration"]}
        self.reads["/v1/policy-registrations/detail"] = (registration, "assignments")
        text = "".join(path.read_text(encoding="utf-8") for path in contracts.glob("*.md"))
        documented = {route[1] for route in ROUTE.finditer(text)}
        missing = documented - {route.replace(newest, "{id}") for route in self.reads}
        problems = [f"{route} is a new route that this test does not read" for route in sorted(missing)]
        for route, (query, expected) in self.reads.items():
            try:
                _ = self._read(route, query, expected)
            except TestedVersionsError as error:
                problems.append(str(error))
        for problem in problems:
            print(f"::error::{problem}", flush=True)
        expect("Views with a problem", len(problems), 0)
        print(f"{len(self.reads)} routes answered as expected", flush=True)

    def _read(self, route: str, query: dict[str, str], expected: str) -> object:
        answer = self.browser.read(route, query)
        if answer.status != http.client.OK or expected not in answer.body.decode():
            message = f"{route} answered {answer.status} without {expected!r}: {answer.body[:300]!r}"
            raise TestedVersionsError(message)
        return answer.json()


def check(images: Images, program: str, contracts: Path, override: str) -> None:
    """Run the whole test."""
    repository = Repository(1, NAME, {VIEWER: "admin"})
    world = World(OWNER, [repository], {VIEWER: "ada"}, [VIEWER])
    with tempfile.TemporaryDirectory() as directory, Stack(images, IDENTITY, github(world, directory), override) as stack:
        stack.collector_settings = {
            "GITHUB_COLLECTOR_SCOPES": f"{OWNER}/*",
            f"GITHUB_COLLECTOR_TOKEN_{re.sub('[^A-Z0-9]', '_', OWNER.upper())}": "synthetic-collector-token",
        }
        step("Start all services with one command")
        if not stack.up():
            message = "docker compose up failed"
            raise TestedVersionsError(message)
        stack.check_images(images)
        print(stack.query("select version()"), flush=True)
        wait_for("the ledger is ready", stack.ledger_ready)
        wait_for("the gateway is ready", stack.gateway_ready)

        step("Report, register and record with the command line tool")
        project = Project(Path(directory), program, stack.gateway)
        print(project.register(), flush=True)
        commit = project.push()
        project.check()
        project.record()
        repository.push(commit)
        wait_for("the ledger knows the head", lambda: stack.query("select commit_sha from repository_current_heads") == commit)

        step("Sign in, bind the policy and set the monitoring")
        browser = Browser(stack.cockpit, VIEWER)
        binding = {"owner": SCOPE, "policy": POLICY}
        expect("Bind the policy", browser.write("/v1/policy-bindings", binding), http.client.NO_CONTENT)
        monitoring = {"repository": SOURCE, "mode": "lenient", "note": "Example note"}
        expect("Set the monitoring", browser.write("/v1/repositories/monitoring", monitoring), http.client.NO_CONTENT)

        step("Read every view")
        time.sleep(3)
        Reads(browser, commit).check(contracts)
        expect("Clear the monitoring", browser.write("/v1/repositories/monitoring/clear", {"repository": SOURCE}), http.client.NO_CONTENT)
        expect("Unbind the policy", browser.write("/v1/policy-bindings/remove", binding), http.client.NO_CONTENT)
        expect("Requests that the stand-in for GitHub does not know", world.unknown, [])


if __name__ == "__main__":
    target, executable, routes, *others = sys.argv[1:]
    run(lambda: check(load(target), executable, Path(routes), Path(others[0]).read_text(encoding="utf-8") if others else ""))
