"""Start, update and observe one installation from a Compose file of this repository."""

import http.client
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import IO, Self, TypedDict, cast, override
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent.parent
EDGE = ROOT / "compose/compose.edge.yaml"
SETTINGS = ROOT / "compose/example.env"
API_KEY = (ROOT / "compose/example-key.txt").read_text(encoding="utf-8").strip()
COMPONENTS = ("ledger", "gateway", "github-collector", "cockpit")
IMAGE = re.compile(r"image: ghcr\.io/please-behave/(?P<name>[a-z-]+):\S+")
READY_SECONDS = 120


class Version(TypedDict):
    """One released component image."""

    version: str
    digest: str


type Images = dict[str, Version]


class TestedVersionsError(Exception):
    """A statement about the tested versions that did not hold."""


def reference(name: str, image: Version) -> str:
    """Return the full name of a component image."""
    return f"ghcr.io/please-behave/{name}:v{image['version']}@{image['digest']}"


def render(compose: str, images: Images) -> str:
    """Replace only the component images, as Renovate and Dependabot do."""
    return IMAGE.sub(lambda match: f"image: {reference(match['name'], images[match['name']])}", compose)


def load(path: str) -> Images:
    """Read the images of a file with the fields of a platform.json."""
    return cast("dict[str, Images]", json.loads(Path(path).read_text(encoding="utf-8")))["images"]


def free_port() -> int:
    """Return a port that is free on this machine now."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return cast("tuple[str, int]", probe.getsockname())[1]


def wait_for(what: str, holds: Callable[[], bool], seconds: float = READY_SECONDS) -> None:
    """Wait until a condition holds and name it when it never does."""
    deadline = time.monotonic() + seconds
    while not holds():
        if time.monotonic() > deadline:
            message = f"Waited {seconds:.0f} seconds in vain: {what}"
            raise TestedVersionsError(message)
        time.sleep(0.5)


def step(title: str) -> None:
    """Announce a step in the job log."""
    print(f"== {title}", flush=True)


def expect(what: str, found: object, expected: object) -> None:
    """Compare one fact."""
    if found != expected:
        message = f"{what}: expected {expected!r}, got {found!r}"
        raise TestedVersionsError(message)


class Answer:
    """The answer to one HTTP request."""

    def __init__(self, status: int, body: bytes, headers: list[tuple[str, str]]) -> None:
        """Keep what the tests read."""
        self.status: int = status
        self.body: bytes = body
        self.headers: list[tuple[str, str]] = headers

    def json(self) -> object:
        """Return the JSON body."""
        return cast("object", json.loads(self.body))


class _KeepRedirects(HTTPRedirectHandler):
    @override
    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: http.client.HTTPMessage,
        newurl: str,
    ) -> None:
        """Hand redirects to the caller."""


def send(url: str, body: object = None, headers: dict[str, str] | None = None) -> Answer:
    """Send one request and return any HTTP answer. A missing answer raises OSError."""
    data = None if body is None else json.dumps(body).encode()
    request = Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        opener = build_opener(ProxyHandler({}), _KeepRedirects())
        with cast("http.client.HTTPResponse", opener.open(request, timeout=15)) as response:
            return Answer(response.status, response.read(), response.getheaders())
    except HTTPError as error:
        return Answer(error.code, error.read(), list(error.headers.items()))


class Stack:
    """An installation of its own, removed with its data at the end."""

    def __init__(self, images: Images, *overrides: str, compose: Path = EDGE) -> None:
        """Render the Compose file with the given images."""
        self.directory: Path = Path(tempfile.mkdtemp(prefix="please-platform-"))
        self.project: str = re.sub(r"[^a-z0-9-]", "", self.directory.name.lower())
        self.template: str = compose.read_text(encoding="utf-8")
        self.overrides: tuple[str, ...] = overrides
        self.files: list[Path] = []
        self.follower: subprocess.Popen[bytes] | None = None
        self.collector_settings: dict[str, str] = {
            "GITHUB_COLLECTOR_SCOPES": "example-team/*",
            "GITHUB_COLLECTOR_TOKEN_EXAMPLE_TEAM": "synthetic-collector-token",
        }
        # An update must meet the same address again, so Docker does not choose the ports.
        self.ports: dict[str, int] = {name: free_port() for name in ("GATEWAY_HOST_PORT", "COCKPIT_HOST_PORT")}
        self.gateway: str = f"http://127.0.0.1:{self.ports['GATEWAY_HOST_PORT']}"
        self.cockpit: str = f"http://127.0.0.1:{self.ports['COCKPIT_HOST_PORT']}"
        self.use(images)

    def __enter__(self) -> Self:
        """Nothing runs yet."""
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> None:
        """Print the logs of a failure and remove everything."""
        if error is not None:
            print(f"::error::{error}", flush=True)
            for log in sorted(self.directory.glob("*.log")):
                print(f"::group::{log.stem}\n{log.read_text(encoding='utf-8', errors='replace')}\n::endgroup::")
            print(self.compose("ps", "--all", check=False), self.compose("logs", "--no-color", "--tail", "80", check=False), flush=True)
        _ = self.compose("down", "--volumes", "--remove-orphans", check=False)
        if self.follower is not None:
            self.follower.terminate()

    def use(self, images: Images) -> None:
        """Change the image tags of the installation. Nothing restarts yet."""
        _ = (self.directory / "compose.yaml").write_text(render(self.template, images), encoding="utf-8")
        self.set_overrides(*self.overrides)

    def set_overrides(self, *overrides: str) -> None:
        """Change what the test adds to the published file."""
        self.files = [self.directory / "compose.yaml"]
        for number, content in enumerate(filter(None, overrides)):
            self.files.append(self.directory / f"override-{number}.yaml")
            _ = self.files[-1].write_text(content, encoding="utf-8")

    def _command(self, *arguments: str) -> tuple[list[str], dict[str, str]]:
        collector = self.directory / "collector.env"
        _ = collector.write_text("".join(f"{key}={value}\n" for key, value in self.collector_settings.items()), encoding="utf-8")
        files = [argument for file in self.files for argument in ("-f", str(file))]
        command = ["docker", "compose", "--progress", "plain", "--env-file", str(SETTINGS), "--profile", "collector"]
        environment = {key: value for key, value in os.environ.items() if key.startswith("DOCKER_") or key in {"PATH", "HOME"}}
        environment |= {name: str(port) for name, port in self.ports.items()}
        environment["GITHUB_COLLECTOR_ENV_FILE"] = str(collector)
        return [*command, *files, "-p", self.project, *arguments], environment

    def compose(self, *arguments: str, check: bool = True) -> str:
        """Run a Compose command and return its output."""
        command, environment = self._command(*arguments)
        done = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
        if check and done.returncode != 0:
            message = f"docker compose {arguments[0]} ended with {done.returncode}: {done.stderr[-2000:]}"
            raise TestedVersionsError(message)
        return done.stdout

    def up(self, *options: str) -> bool:
        """Run the one command of the guide and return whether it succeeded."""
        command, environment = self._command("up", "-d", "--pull", "never", "--no-build", *options)
        done = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
        print(done.stderr if done.returncode == 0 else f"up ended with {done.returncode}: {done.stderr}", flush=True)
        return done.returncode == 0

    def follow(self, name: str) -> None:
        """Keep the logs of the containers that an update is about to remove."""
        command, environment = self._command("logs", "--follow", "--no-color", "--timestamps")
        with (self.directory / f"{name}.log").open("wb") as log:
            self.follower = subprocess.Popen(command, env=environment, stdout=log, stderr=subprocess.STDOUT)

    def query(self, statement: str) -> str:
        """Read from the ledger's database."""
        psql = ["psql", "-U", "ledger", "-d", "ledger", "-v", "ON_ERROR_STOP=1", "-Atc", statement]
        return self.compose("exec", "-T", "postgres", *psql).strip()

    def ledger_ready(self) -> bool:
        """Return whether the ledger answers and accepts its schema."""
        command, environment = self._command("exec", "-T", "postgres", "wget", "-T", "3", "-qO", "/dev/null", "http://ledger:8080/readyz")
        return subprocess.run(command, env=environment, capture_output=True, check=False).returncode == 0

    def gateway_ready(self) -> bool:
        """Return whether the gateway takes requests."""
        try:
            return send(f"{self.gateway}/readyz").status == http.client.NO_CONTENT
        except OSError:
            return False

    def check_images(self, images: Images) -> None:
        """Compare what runs with what should be tested."""
        configured = self.compose("config", "--images").split()
        expected = {reference(name, images[name]) for name in COMPONENTS}
        if not expected <= set(configured):
            message = f"The installation does not use {sorted(expected - set(configured))}"
            raise TestedVersionsError(message)
        for image in sorted(expected):
            print(image, flush=True)


def run(test: Callable[[], None]) -> None:
    """Run one test and turn a failed statement into the exit code."""
    try:
        test()
    except TestedVersionsError as failure:
        sys.exit(str(failure))
