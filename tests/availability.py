"""Submit reports to the gateway until a stop file appears and fail when one was refused."""

import json
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, cast
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

if TYPE_CHECKING:
    from http.client import HTTPResponse

CREATED = 201


def submit(gateway: str, key: str, number: int) -> int | str:
    """Return the HTTP status, or the reason why there was none."""
    report = {
        "schema_version": 1,
        "repository": "git.example.org/team/availability-probe",
        "commit": f"{number:040x}",
        "execution_points": ["pre-push"],
        "overall": "PASS",
        "results": [{"id": "probe", "kind": "check", "status": "PASS"}],
    }
    request = Request(
        f"{gateway}/v1/attestations",
        data=json.dumps(report).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with cast("HTTPResponse", build_opener(ProxyHandler({})).open(request, timeout=10)) as response:
            return response.status
    except URLError as error:
        return str(error)


def main() -> None:
    """Probe five times a second and report every refusal."""
    gateway, key_file, stop_file = sys.argv[1:]
    key = Path(key_file).read_text(encoding="utf-8").strip()
    submitted = 0
    refusals: list[int | str] = []
    while not Path(stop_file).exists():
        submitted += 1
        outcome = submit(gateway, key, submitted)
        if outcome != CREATED:
            refusals.append(outcome)
        time.sleep(0.2)
    print(f"{submitted} reports submitted, {len(refusals)} refused: {refusals[:5]}")
    sys.exit(1 if refusals else 0)


if __name__ == "__main__":
    main()
