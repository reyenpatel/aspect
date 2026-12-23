"""HTTP GET with retries, polite spacing per host, and one cached copy per refresh cycle."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

DEFAULT_USER_AGENT = "conditions-fetcher/0.1"
RETRY_STATUS = {408, 429, 500, 502, 503, 504}
MAX_WAIT_S = 60.0
# avalanche.org's robots.txt asks for 10 s between requests; everyone else gets a short pause.
HOST_SPACING_S = {"api.avalanche.org": 10.0}
DEFAULT_SPACING_S = 0.3


class SourceError(Exception):
    """A source could not be read: network failure, bad status, or a response we can't parse."""


def user_agent() -> str:
    """The owner's contact string if they set one (.env.example), else a generic client name."""
    return os.environ.get("CONTACT_USER_AGENT") or DEFAULT_USER_AGENT


def _open(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body: bytes = resp.read()
    return body


class Fetcher:
    """One refresh cycle. Regions that share a feed (e.g. avalanche.org) download it once."""

    def __init__(
        self,
        opener: Callable[[str, float], bytes] = _open,
        sleep: Callable[[float], None] = time.sleep,
        attempts: int = 4,
        timeout: float = 45.0,
    ) -> None:
        self._open = opener
        self._sleep = sleep
        self._attempts = attempts
        self._timeout = timeout
        self._cache: dict[str, bytes] = {}
        self._failed: dict[str, SourceError] = {}
        self._last: dict[str, float] = {}

    def _space_out(self, host: str) -> None:
        gap = HOST_SPACING_S.get(host, DEFAULT_SPACING_S)
        if host in self._last:
            wait = gap - (time.monotonic() - self._last[host])
            if wait > 0:
                self._sleep(wait)
        self._last[host] = time.monotonic()

    def get(self, url: str) -> bytes:
        if url in self._cache:
            return self._cache[url]
        if url in self._failed:  # already retried this cycle: don't hammer a source that is down
            raise self._failed[url]
        host = urlsplit(url).netloc
        problem = "no attempt made"
        for attempt in range(self._attempts):
            self._space_out(host)
            wait = float(2**attempt)
            try:
                body = self._open(url, self._timeout)
            except urllib.error.HTTPError as e:
                problem = f"HTTP {e.code}"
                if e.code not in RETRY_STATUS:
                    break
                after = e.headers.get("Retry-After", "") if e.headers else ""
                if after.isdigit():
                    wait = float(after)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                problem = str(getattr(e, "reason", e)) or type(e).__name__
            else:
                self._cache[url] = body
                return body
            if attempt + 1 < self._attempts:
                self._sleep(min(wait, MAX_WAIT_S))
        self._failed[url] = SourceError(f"{host}: {problem}")
        raise self._failed[url]

    def text(self, url: str) -> str:
        return self.get(url).decode("utf-8", errors="replace")

    def json(self, url: str) -> Any:
        try:
            return json.loads(self.get(url))
        except ValueError as e:
            raise SourceError(f"{urlsplit(url).netloc}: response is not valid JSON") from e
