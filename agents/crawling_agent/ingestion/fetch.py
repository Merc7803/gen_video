from __future__ import annotations

import time
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass
from typing import Any, Callable

from crawling_agent.ingestion.base import SourceFetchError
from crawling_agent.ingestion.url_safety import Resolver, default_resolver, validate_fetch_url


@dataclass(frozen=True)
class FetchPolicy:
    timeout_seconds: float = 20.0
    user_agent: str = "CrawlingAgent/0.1"
    retries: int = 0
    backoff_seconds: float = 0
    max_redirects: int = 5
    max_response_bytes: int = 2_000_000
    respect_robots: bool = True


@dataclass(frozen=True)
class WebFetchResponse:
    status: int
    body: bytes
    url: str


class RobotsDisallowedError(SourceFetchError):
    """Raised when robots.txt disallows fetching a URL."""


class ResponseTooLargeError(SourceFetchError, OSError):
    """Raised when a fetched response exceeds the configured byte limit."""


class WebFetcher:
    def __init__(
        self,
        policy: FetchPolicy | None = None,
        opener: Any | None = None,
        resolver: Resolver = default_resolver,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.policy = policy or FetchPolicy()
        self.opener = opener or urllib.request.build_opener(_NoRedirectHandler)
        self.resolver = resolver
        self.sleep = sleep
        self._robots_cache: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def fetch(self, url: str) -> WebFetchResponse:
        last_error: OSError | None = None
        for attempt in range(self.policy.retries + 1):
            try:
                return self._fetch_once(url)
            except OSError as exc:
                last_error = exc
                if attempt >= self.policy.retries:
                    raise
                if self.policy.backoff_seconds > 0:
                    self.sleep(self.policy.backoff_seconds)
        if last_error is not None:
            raise last_error
        raise SourceFetchError(f"unable to fetch {url}")

    def validate_url(self, url: str) -> None:
        validate_fetch_url(url, resolver=self.resolver)
        self._enforce_robots(url)

    def _fetch_once(self, url: str) -> WebFetchResponse:
        current_url = url
        for _ in range(self.policy.max_redirects + 1):
            self.validate_url(current_url)
            response = self._open(current_url)
            status = _response_status(response)
            if 300 <= status < 400:
                location = response.getheader("Location")
                if not location:
                    raise ValueError(f"redirect missing Location header: {current_url}")
                current_url = urllib.parse.urljoin(current_url, location)
                continue
            body = _read_limited(response, self.policy.max_response_bytes)
            if _is_robots_url(current_url):
                self._cache_robots_response(current_url, status, body)
            return WebFetchResponse(
                status=status,
                body=body,
                url=current_url,
            )
        raise ValueError(f"redirect limit exceeded for {url}")

    def _open(self, url: str) -> Any:
        request = urllib.request.Request(url, headers={"User-Agent": self.policy.user_agent})
        return self.opener.open(request, timeout=self.policy.timeout_seconds)

    def _enforce_robots(self, url: str) -> None:
        if not self.policy.respect_robots or _is_robots_url(url):
            return
        parser = self._robots_parser_for(url)
        if parser is not None and not parser.can_fetch(self.policy.user_agent, url):
            raise RobotsDisallowedError(f"robots.txt disallows fetch: {url}")

    def _robots_parser_for(self, url: str) -> urllib.robotparser.RobotFileParser | None:
        origin = _origin_url(url)
        if origin in self._robots_cache:
            return self._robots_cache[origin]

        robots_url = urllib.parse.urljoin(origin, "/robots.txt")
        try:
            validate_fetch_url(robots_url, resolver=self.resolver)
            with self._open(robots_url) as response:
                status = _response_status(response)
                if status >= 400:
                    self._robots_cache[origin] = None
                    return None
                body = _read_limited(response, self.policy.max_response_bytes)
            parser = urllib.robotparser.RobotFileParser()
            parser.parse(body.decode("utf-8", errors="replace").splitlines())
            self._robots_cache[origin] = parser
            return parser
        except ResponseTooLargeError:
            self._robots_cache[origin] = None
            raise
        except OSError:
            self._robots_cache[origin] = None
            return None

    def _cache_robots_response(self, robots_url: str, status: int, body: bytes) -> None:
        origin = _origin_url(robots_url)
        if status >= 400:
            self._robots_cache[origin] = None
            return
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(body.decode("utf-8", errors="replace").splitlines())
        self._robots_cache[origin] = parser


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None

    def http_error_301(self, req: Any, fp: Any, code: int, msg: str, headers: Any) -> Any:
        return urllib.response.addinfourl(fp, headers, req.full_url, code)

    http_error_302 = http_error_303 = http_error_307 = http_error_308 = http_error_301


def _is_robots_url(url: str) -> bool:
    parsed = urllib.parse.urlsplit(url)
    return parsed.path.rstrip("/") == "/robots.txt"


def _origin_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(f"URL must be absolute: {url}")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/", "", ""))


def _response_status(response: Any) -> int:
    status = getattr(response, "status", None)
    if status is None:
        status = response.getcode()
    return int(status)


def _read_limited(response: Any, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    chunk_size = min(64 * 1024, max_bytes + 1)
    while True:
        chunk = response.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ResponseTooLargeError(f"response exceeds max_response_bytes={max_bytes}")
        chunks.append(chunk)
    return b"".join(chunks)
