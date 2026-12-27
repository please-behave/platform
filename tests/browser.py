"""Use the cockpit as a person with a browser does."""

import http.client
from typing import TypedDict, cast
from urllib.parse import parse_qs, urlencode, urlsplit

from stack import Answer, TestedVersionsError, send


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

    def read(self, path: str, query: dict[str, str] | None = None) -> Answer:
        """Return the answer to a read that no cache of the cockpit gives."""
        return self._get(f"{path}?{urlencode(query)}" if query else path)

    def write(self, path: str, body: object) -> int:
        """Return the status of a write from the pages of the cockpit."""
        return send(f"{self.cockpit}{path}", body, {**self._headers(), "Sec-Fetch-Site": "same-origin"}).status

    def _headers(self) -> dict[str, str]:
        cookies = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        return {"Cache-Control": "no-cache", **({"Cookie": cookies} if cookies else {})}

    def _get(self, path: str) -> Answer:
        answer = send(f"{self.cockpit}{path}", headers=self._headers())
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
