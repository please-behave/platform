"""Answer the few GitHub requests that the collector and the sign-in of the cockpit make.

The published images know GitHub's addresses by heart, so the containers resolve the names to this server and trust
the certificate authority that it creates for one run.
"""

import errno
import json
import ssl
import subprocess
import textwrap
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast, override
from urllib.parse import parse_qs, urlsplit

HOSTS = ("api.github.com", "github.com")
COMMIT = "a" * 40
HTTPS = 443


@dataclass
class Repository:
    """A repository of the example organization."""

    id: int
    name: str
    readers: dict[int, str]
    commit: str = COMMIT
    pushed_at: str = "2026-12-01T10:00:00Z"

    def push(self, commit: str) -> None:
        """Move the default branch now."""
        self.commit = commit
        self.pushed_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class World:
    """What GitHub knows. A test changes it while the server runs."""

    owner: str
    repositories: list[Repository]
    users: dict[int, str]
    owners: list[int]
    unknown: list[str] = field(default_factory=list)


def describe(owner: str, repository: Repository) -> dict[str, object]:
    """Return a repository as the REST API does."""
    return {
        "id": repository.id,
        "node_id": f"R_{repository.id}",
        "name": repository.name,
        "default_branch": "main",
        "archived": False,
        "fork": False,
        "private": True,
        "pushed_at": repository.pushed_at,
        "owner": {"login": owner},
    }


def collaborators(world: World, name: str) -> list[dict[str, object]]:
    """Return who may do what in a repository."""
    levels = ("pull", "triage", "push", "maintain", "admin")
    return [
        {"id": user, "permissions": {level: levels.index(level) <= levels.index(permission) for level in levels}}
        for repository in world.repositories
        if repository.name == name
        for user, permission in repository.readers.items()
    ]


def nodes(world: World, body: dict[str, object]) -> dict[str, object]:
    """Answer the two GraphQL queries of the collector."""
    query = cast("str", body["query"])
    wanted = cast("dict[str, list[str]]", body["variables"])["ids"]
    known = {f"R_{repository.id}": repository for repository in world.repositories}
    if "defaultBranchRef" in query:
        found: list[object] = [
            {"defaultBranchRef": {"name": "main", "target": {"oid": known[node].commit, "committedDate": known[node].pushed_at}}}
            for node in wanted
        ]
    else:
        found = [{"first": {"id": "B_1"}, "second": None, "third": None} for _ in wanted]
    return {"data": {"nodes": found}}


def answer(world: World, path: str, authorization: str) -> object | None:
    """Return the answer to a read, or nothing for a path that nobody should ask for."""
    if path == "/user":
        user = int(authorization.rpartition("-")[2])
        return {"id": user, "login": world.users[user], "name": None}
    fixed: dict[str, object] = {
        f"/users/{world.owner}": {"login": world.owner, "id": 900, "type": "Organization"},
        f"/orgs/{world.owner}/repos": [describe(world.owner, repository) for repository in world.repositories],
        f"/orgs/{world.owner}/members": [{"id": user} for user in world.owners],
        f"/orgs/{world.owner}/properties/values": [
            {"repository_full_name": f"{world.owner}/{repository.name}", "properties": [{"property_name": "team", "value": "shop"}]}
            for repository in world.repositories
        ],
    }
    if path in fixed:
        return fixed[path]
    parts = path.strip("/").split("/")
    if parts[:2] == ["repos", world.owner] and parts[3:] == ["collaborators"]:
        return collaborators(world, parts[2])
    return None


def certify(directory: Path) -> tuple[Path, Path, Path]:
    """Create an authority and a server certificate, and return authority, certificate and key."""
    authority, authority_key = directory / "authority.pem", directory / "authority.key"
    certificate, key, request, extensions = (directory / name for name in ("server.pem", "server.key", "server.csr", "server.cnf"))
    _ = extensions.write_text(f"subjectAltName={','.join(f'DNS:{host}' for host in HOSTS)}\nbasicConstraints=CA:FALSE\n", encoding="utf-8")
    new = ["openssl", "req", "-newkey", "rsa:2048", "-nodes", "-subj"]
    own = ["-x509", "-days", "2", "-addext", "keyUsage=critical,keyCertSign", "-keyout", str(authority_key), "-out", str(authority)]
    sign = ["openssl", "x509", "-req", "-days", "2", "-in", str(request), "-CA", str(authority), "-CAkey", str(authority_key)]
    commands = (
        [*new, "/CN=Example authority", *own],
        [*new, "/CN=Example GitHub", "-keyout", str(key), "-out", str(request)],
        [*sign, "-CAcreateserial", "-extfile", str(extensions), "-out", str(certificate)],
    )
    for command in commands:
        _ = subprocess.run(command, check=True, capture_output=True)
    authority.chmod(0o644)
    return authority, certificate, key


def handler(world: World) -> type[BaseHTTPRequestHandler]:
    """Return the request handler for one world."""

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status: int, body: object) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            _ = self.wfile.write(data)

        def _reply_or_note(self, body: object | None) -> None:
            if body is None:
                world.unknown.append(f"{self.command} {self.path}")
            self._reply(200 if body is not None else 404, body)

        def do_GET(self) -> None:
            self._reply_or_note(answer(world, urlsplit(self.path).path, self.headers.get("Authorization", "")))

        def do_POST(self) -> None:
            data = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/graphql":
                self._reply(200, nodes(world, cast("dict[str, object]", json.loads(data))))
            elif self.path == "/login/oauth/access_token":
                # The code names the user who agreed.
                code = parse_qs(data.decode())["code"][0]
                self._reply(200, {"access_token": f"synthetic-{code}", "token_type": "bearer", "scope": ""})
            else:
                self._reply_or_note(None)

        @override
        def log_message(self, format: str, *args: object) -> None:
            """Print no request, the unexpected ones are kept."""

    return Handler


def listen(world: World) -> ThreadingHTTPServer:
    """Take the port, which something else on a fresh runner has held for a moment before."""
    for _ in range(30):
        try:
            return ThreadingHTTPServer(("0.0.0.0", HTTPS), handler(world))
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            time.sleep(1)
    sockets = subprocess.run(
        ["/usr/bin/sudo", "-n", "/usr/bin/ss", "-antp", f"sport = :{HTTPS}"], capture_output=True, text=True, check=False
    )
    message = f"Port {HTTPS} stays in use:\n{sockets.stdout}"
    raise RuntimeError(message)


def serve(world: World, directory: Path) -> Path:
    """Serve GitHub in the background and return the authority that its clients have to trust."""
    authority, certificate, key = certify(directory)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    server = listen(world)
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return authority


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


def github(world: World, directory: str) -> str:
    """Start the stand-in and return what an installation needs to use it."""
    return trusting(serve(world, Path(directory)))
