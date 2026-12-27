"""A repository whose real `please` program delivers everything it can to a gateway.

GitHub signs the identity of the running workflow job. So the repository goes by the name of the one that runs the
test, and everything but the hook reports needs a job with `id-token: write`.
"""

import os
import shutil
import subprocess
from pathlib import Path

from stack import API_KEY, TestedVersionsError

OWNER, _, NAME = os.environ.get("GITHUB_REPOSITORY", "example-team/example").lower().partition("/")
SOURCE = f"github.com/{OWNER}/{NAME}"
VERSION = "1.0.0"
TARGET = "production"
RULE = {"source": SOURCE, "path": "rules/checks/readme", "id": "readme"}
RULE_SET = {"source": SOURCE, "path": "rulesets/baseline", "id": "baseline"}
POLICY = {"source": SOURCE, "path": "policies", "ref": os.environ.get("GITHUB_REF", "refs/heads/main")}
# The gateway of the test accepts the identity of this repository.
IDENTITY = f"""
services:
  gateway:
    environment:
      GATEWAY_GITHUB_OIDC_REPOSITORIES: {OWNER}/{NAME}
      GATEWAY_GITHUB_OIDC_AUDIENCE: "http://127.0.0.1:${{GATEWAY_HOST_PORT}}"
      GATEWAY_RATE_LIMIT_PER_MINUTE: "100000"
"""
CONFIGURATION = f"""kind = "please-behave/project"
format = 2
project = "Example"

[publish]
run_at = ["pre-commit", "pre-push"]
repository = "{SOURCE}"

[[targets]]
name = "{TARGET}"
description = "The example as customers see it"

[[imports]]
git = "https://{SOURCE}.git"
path = "{RULE_SET["path"]}"
ref = """
FILES = {
    "README.md": "# Example\n",
    "rulesets/baseline/ruleset.toml": f"""kind = "please-behave/rule-set"
format = 2
id = "baseline"
name = "Baseline"
version = "{VERSION}"
description = "What the example provides"
run_at = ["pre-commit", "pre-push", "check"]
rules = ["{RULE["path"]}"]
""",
    "rulesets/baseline/ruleset.yaml": """purpose: Give the example what its readers need.
audience: The example.
commonality: The rule asks for something that every repository needs.
rules:
  - rule: readme
    role: Makes sure that a reader finds an introduction.
admission:
  - The rule applies to every repository.
execution_points: Before the push for a fast answer, and in CI because only CI runs count for a requirement.
""",
    "rules/checks/readme/rule.toml": f"""kind = "please-behave/rule"
format = 2
id = "readme"
version = "{VERSION}"
name = "Readme"
description = "The example has a README"

[check]
command = "test -s README.md"
""",
    "rules/checks/readme/rule.yaml": """purpose: Keep the example explained.
problem: A repository without a README tells nobody what it is for.
value: Everybody finds an introduction.
conditions:
  - statement: The README is not empty.
    rationale: An empty file explains nothing.
success_criteria:
  - An empty README fails.
out_of_scope:
  - description: What the README says.
limitations:
  - A README without meaning passes.
placement: Every example has a README.
""",
    "policies/policy.toml": f"""kind = "please-behave/policy"
format = 2

[classes.everyone]
type = "all"

[[assignments]]
rule_set = {{ source = "{SOURCE}", path = "{RULE_SET["path"]}", id = "baseline" }}
classes = ["everyone"]
stages = [{{ date = "2026-01-01", minimum_version = "{VERSION}" }}]
""",
}


class Project:
    """A clone with hooks and a remote on this machine."""

    def __init__(self, directory: Path, program: str, gateway: str) -> None:
        """Create the repository and install the hooks."""
        self.work: Path = directory / "work"
        self.remote: Path = directory / "remote.git"
        self.gateway: str = gateway
        self.program: str = str(Path(program).resolve())
        git = shutil.which("git") or "git"
        kept = {name: value for name, value in os.environ.items() if name.startswith(("ACTIONS_ID_TOKEN_", "GITHUB_"))}
        # The hooks call `please` by name. The identity of the person at the machine and their settings stay outside.
        self.environment: dict[str, str] = kept | {
            "PATH": f"{Path(self.program).parent}:{Path(git).parent}:/usr/bin:/bin",
            "HOME": str(directory),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": str(directory / "gitconfig"),
            "PLEASE_GATEWAY_URL": gateway,
            "PLEASE_GATEWAY_KEY": API_KEY,
        }
        # The address of the repository leads to the remote on this machine.
        address = f'[url "{self.remote}"]\n\tinsteadOf = https://{SOURCE}.git\n'
        settings = f"{address}[user]\n\tname = Example Author\n\temail = author@example.org\n"
        _ = (directory / "gitconfig").write_text(settings, encoding="utf-8")
        _ = self._git("init", "-q", "--bare", "--initial-branch=main", str(self.remote), where=directory)
        _ = self._git("init", "-q", "--initial-branch=main", str(self.work), where=directory)
        for name, content in FILES.items():
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            _ = path.write_text(content, encoding="utf-8")
        _ = self._git("remote", "add", "origin", f"https://{SOURCE}.git")
        rule_set = self.push()
        _ = self.please("trust", f"https://{SOURCE}.git")
        (self.work / ".please").mkdir()
        _ = (self.work / ".please/config.toml").write_text(f'{CONFIGURATION}"{rule_set}"\n', encoding="utf-8")
        _ = self.please("sync", "--yes")

    def _run(self, command: list[str], where: Path) -> str:
        done = subprocess.run(command, cwd=where, env=self.environment, capture_output=True, text=True, check=False)
        output = done.stdout + done.stderr
        if done.returncode != 0:
            message = f"{' '.join(command)} ended with {done.returncode}: {output[-3000:]}"
            raise TestedVersionsError(message)
        return output

    def _git(self, *arguments: str, where: Path | None = None) -> str:
        return self._run(["git", *arguments], where or self.work)

    def please(self, *arguments: str) -> str:
        """Run the program and return what it printed."""
        return self._run([self.program, *arguments, "--no-color"], self.work)

    def push(self) -> str:
        """Commit and push as a developer does, and return the commit. The hooks report."""
        _ = self._git("add", ".")
        print(self._git("commit", "--allow-empty", "-m", "Change the example"), flush=True)
        print(self._git("push", "origin", "HEAD:refs/heads/main"), flush=True)
        return self._git("rev-parse", "HEAD").strip()

    def check(self) -> None:
        """Run the rules and report as a workflow does."""
        _ = self.please("run", "--at", "check")
        print(self.please("publish", "--gateway-url", self.gateway), flush=True)

    def register(self) -> str:
        """Register everything that the repository provides."""
        return self.please("register", "--gateway-url", self.gateway)

    def record(self) -> None:
        """Record a release and its deployment."""
        arguments = ["--gateway-url", self.gateway, "--version", VERSION]
        print(self.please("record", "release", *arguments), flush=True)
        print(self.please("record", "deployment", *arguments, "--target", TARGET, "--repository", SOURCE), flush=True)
