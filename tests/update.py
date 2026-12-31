"""Update a filled installation with the one command of the guide while deliveries arrive.

python3 tests/update.py START TARGET COMPOSE [--failing-migration] [--and-back]
START and TARGET name the images like a platform.json, COMPOSE is the Compose file of START. Only its image tags change, as
Renovate and Dependabot do it.
"""

import http.client
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.error import URLError

from stack import API_KEY, COMPONENTS, Images, Stack, TestedVersionsError, load, run, send, step, wait_for

REPOSITORY = "git.example.org/team/update-example"
RETRY_SECONDS = 60
SENDERS = 4
# The senders share one key and deliver more than its default limit allows.
NO_RATE_LIMIT = """
services:
  gateway:
    environment:
      GATEWAY_RATE_LIMIT_PER_MINUTE: "100000"
"""
# Every update replaces the gateway and the ledger, also when both versions contain the same one.
REPLACED = """
services:
  gateway:
    labels:
      example.update: "{number}"
  ledger:
    labels:
      example.update: "{number}"
"""
TAKEN = {201, 202}
BROKEN_MIGRATION = """
services:
  migrate:
    environment:
      LEDGER_DATABASE_URL: postgresql://ledger:wrong-password@postgres:5432/ledger
"""


def attestation(commit: str) -> dict[str, object]:
    """Return a hook report."""
    return {
        "schema_version": 1,
        "repository": REPOSITORY,
        "commit": commit,
        "execution_points": ["pre-push"],
        "overall": "PASS",
        "results": [{"id": "readme", "kind": "check", "status": "PASS"}],
    }


def push(commit: str) -> dict[str, object]:
    """Return a record of a push."""
    return {
        "repository": REPOSITORY,
        "ref_updates": [{"ref": "refs/heads/main", "old": None, "new": commit}],
        "commits": [{"commit": commit, "run_ids": []}],
        "truncated": False,
    }


class Traffic:
    """Developers who report without a pause and repeat like the CLI with `retry_seconds = 60`."""

    def __init__(self, gateway: str) -> None:
        """Prepare the senders."""
        self.gateway: str = gateway
        self.taken: dict[str, list[str]] = {"attestations": [], "pushes": []}
        self.answers: dict[int, int] = {}
        self.lost: list[str] = []
        self.unanswered: list[float] = []
        self.stopped: threading.Event = threading.Event()
        self.lock: threading.Lock = threading.Lock()
        self.threads: list[threading.Thread] = [threading.Thread(target=self._send_all, daemon=True) for _ in range(SENDERS)]

    def start(self) -> None:
        """Start sending."""
        for thread in self.threads:
            thread.start()

    def stop(self) -> None:
        """Let each sender finish its delivery."""
        self.stopped.set()
        for thread in self.threads:
            thread.join(RETRY_SECONDS + 30)

    def deliver(self, kind: str) -> None:
        """Send one delivery until it is taken or the time of the CLI is over."""
        commit = uuid.uuid4().hex + "0" * 8
        body = attestation(commit) if kind == "attestations" else push(commit)
        began: float | None = None
        pause = 0.5
        while True:
            problem = self._attempt(kind, commit, body)
            now = time.monotonic()
            if problem is None:
                if began is not None:
                    self.unanswered.append(now - began)
                return
            began = began or now
            repeatable, reason = problem
            if not repeatable or now - began > RETRY_SECONDS:
                self.lost.append(f"{kind} after {now - began:.1f} s: {reason}")
                return
            time.sleep(pause)
            pause = min(pause * 2, 5)

    def _attempt(self, kind: str, commit: str, body: object) -> tuple[bool, str] | None:
        try:
            answer = send(f"{self.gateway}/v1/{kind}", body, {"Authorization": f"Bearer {API_KEY}"})
        except URLError as error:
            return not isinstance(error.reason, TimeoutError), repr(error.reason)
        except (http.client.RemoteDisconnected, ConnectionResetError) as error:
            # Docker's port forwarding accepts connections for a container that does not listen. The proxy in front of
            # a real gateway turns that into a 502 of its own, which the CLI repeats.
            return True, repr(error)
        except (OSError, http.client.HTTPException) as error:
            return False, repr(error)
        with self.lock:
            self.answers[answer.status] = self.answers.get(answer.status, 0) + 1
            if answer.status in TAKEN:
                self.taken[kind].append(commit)
                return None
        return answer.status == http.client.SERVICE_UNAVAILABLE, f"{answer.status} {answer.body[:200]!r}"

    def _send_all(self) -> None:
        kinds = ["attestations", "attestations", "pushes"]
        number = 0
        while not self.stopped.is_set():
            self.deliver(kinds[number % len(kinds)])
            number += 1
            time.sleep(0.2)


STORED = {
    "attestations": "select commit_sha from attestations",
    "pushes": "select commit_sha from push_commits",
}


def stored(stack: Stack, kind: str) -> list[str]:
    """Return the commits that the ledger holds, one entry for each stored record."""
    return stack.query(STORED[kind]).split()


def check_arrival(stack: Stack, traffic: Traffic) -> None:
    """Every delivery that the gateway took is in the ledger exactly once."""
    for kind in STORED:
        expected = sorted(traffic.taken[kind])
        wait_for(f"all accepted {kind} are in the ledger", lambda e=expected, k=kind: set(e) <= set(stored(stack, k)))
        found = sorted(stored(stack, kind))
        if found != expected:
            message = f"{len(expected)} {kind} were accepted, the ledger holds {len(found)}, {len(set(found))} of them different"
            raise TestedVersionsError(message)


def check_backfills(stack: Stack) -> None:
    """Every backfill ends."""
    wait_for("no backfill is unfinished", lambda: stack.query("select count(*) from backfills where completed_at is null") == "0")


def check_backup(stack: Stack) -> None:
    """A backup can be restored completely."""
    script = (
        "pg_dump -U ledger -Fc -f /tmp/ledger.dump ledger && createdb -U ledger restored && "
        "pg_restore -U ledger -d restored --exit-on-error /tmp/ledger.dump && dropdb -U ledger restored"
    )
    _ = stack.compose("exec", "-T", "postgres", "sh", "-c", script)


def change(stack: Stack, images: Images, number: int, *options: str) -> None:
    """Change the tags and run the command of the guide."""
    stack.use(images)
    stack.set_overrides(NO_RATE_LIMIT, REPLACED.format(number=number))
    began = time.monotonic()
    if not stack.up(*options):
        message = "docker compose up failed"
        raise TestedVersionsError(message)
    print(f"up took {time.monotonic() - began:.1f} s", flush=True)
    stack.check_images(images)
    wait_for("the ledger is ready", stack.ledger_ready)
    time.sleep(3)


# @verifies REQ-0003
def update(start: Images, target: Images, compose: Path, *, failing: bool, back: bool) -> None:
    """Run the whole update."""
    with Stack(start, NO_RATE_LIMIT, compose=compose) as stack:
        step("Start the previous versions and store data")
        if not stack.up():
            message = "The previous versions did not start"
            raise TestedVersionsError(message)
        wait_for("the previous ledger is ready", stack.ledger_ready)
        traffic = Traffic(stack.gateway)
        wait_for("the gateway takes a report", lambda: _reachable(stack))
        for _ in range(10):
            traffic.deliver("attestations")
            traffic.deliver("pushes")
        check_backup(stack)
        stack.follow("before the update")
        traffic.start()
        time.sleep(3)

        if failing:
            step("Update, but the migration fails")
            stack.use(target)
            stack.set_overrides(NO_RATE_LIMIT, REPLACED.format(number=1), BROKEN_MIGRATION)
            if stack.up():
                message = "docker compose up succeeded although the migration failed"
                raise TestedVersionsError(message)
            wait_for("the gateway holds a report while the ledger is away", lambda: _held(traffic), RETRY_SECONDS)

        step("Update with one command")
        change(stack, target, 2)
        if back:
            step("Go back without migrating, then forward again")
            check_backfills(stack)
            change(stack, start, 3, "--no-deps", *COMPONENTS)
            change(stack, target, 4)
        traffic.stop()

        step("Compare what was accepted with what arrived")
        waits = sorted(traffic.unanswered)
        print(f"answers {traffic.answers}, {len(waits)} deliveries waited, at most {waits[-1] if waits else 0:.1f} s", flush=True)
        if traffic.lost:
            message = f"{len(traffic.lost)} deliveries were lost: {traffic.lost[:3]}"
            raise TestedVersionsError(message)
        check_arrival(stack, traffic)
        check_backfills(stack)
        check_arrival(stack, traffic)


def _reachable(stack: Stack) -> bool:
    try:
        return send(f"{stack.gateway}/readyz").status == http.client.NO_CONTENT
    except OSError:
        return False


def _held(traffic: Traffic) -> bool:
    return traffic.answers.get(http.client.ACCEPTED, 0) > 0


if __name__ == "__main__":
    first, second, file, *options = sys.argv[1:]
    failing, back = ("--failing-migration" in options, "--and-back" in options)
    run(lambda: update(load(first), load(second), Path(file), failing=failing, back=back))
