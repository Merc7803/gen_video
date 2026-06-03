from __future__ import annotations

import socket
import unittest

from crawling_agent.ingestion.fetch import FetchPolicy, ResponseTooLargeError, RobotsDisallowedError, WebFetcher
from crawling_agent.ingestion.url_safety import UnsafeUrlError


class FakeResponse:
    def __init__(self, status: int, body: bytes, headers: dict[str, str] | None = None) -> None:
        self.status = status
        self._body = body
        self._headers = headers or {}
        self.enter_count = 0
        self.exit_count = 0

    def __enter__(self):
        self.enter_count += 1
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.exit_count += 1
        return False

    def read(self, size: int | None = None):
        if size is None or size < 0:
            chunk = self._body
            self._body = b""
            return chunk
        chunk = self._body[:size]
        self._body = self._body[size:]
        return chunk

    def getheader(self, name, default=None):
        return self._headers.get(name, default)


class FakeOpener:
    def __init__(self, responses: dict[str, list[FakeResponse | OSError]]) -> None:
        self.responses = {url: list(values) for url, values in responses.items()}
        self.requests: list[tuple[str, dict[str, str], float]] = []

    def open(self, request, timeout):
        self.requests.append((request.full_url, dict(request.header_items()), timeout))
        responses = self.responses.get(request.full_url)
        if not responses:
            raise OSError(f"unexpected request: {request.full_url}")
        response = responses.pop(0)
        if isinstance(response, OSError):
            raise response
        return response


def public_resolver(host: str, port: int):
    return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", port))]


class FetchPolicyTests(unittest.TestCase):
    def test_web_fetcher_uses_configured_user_agent_timeout_and_retry(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": [FakeResponse(404, b"")],
                "https://example.com/feed.xml": [
                    OSError("temporary network error"),
                    FakeResponse(200, b"ok"),
                ],
            }
        )
        fetcher = WebFetcher(
            policy=FetchPolicy(
                timeout_seconds=7.5,
                user_agent="AgentTest/1.0",
                retries=1,
                backoff_seconds=0,
            ),
            opener=opener,
            resolver=public_resolver,
            sleep=lambda seconds: None,
        )

        response = fetcher.fetch("https://example.com/feed.xml")

        self.assertEqual(response.status, 200)
        self.assertEqual(response.body, b"ok")
        feed_requests = [request for request in opener.requests if request[0] == "https://example.com/feed.xml"]
        self.assertEqual(len(feed_requests), 2)
        self.assertEqual(feed_requests[0][1]["User-agent"], "AgentTest/1.0")
        self.assertEqual(feed_requests[0][2], 7.5)

    def test_web_fetcher_blocks_urls_disallowed_by_robots_txt(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": [
                    FakeResponse(
                        200,
                        b"""
                        User-agent: *
                        Disallow: /private/
                        """,
                    )
                ],
                "https://example.com/private/feed.xml": [FakeResponse(200, b"should not be fetched")],
            }
        )
        fetcher = WebFetcher(opener=opener, resolver=public_resolver)

        with self.assertRaises(RobotsDisallowedError):
            fetcher.fetch("https://example.com/private/feed.xml")

        requested_urls = [request[0] for request in opener.requests]
        self.assertEqual(requested_urls, ["https://example.com/robots.txt"])

    def test_web_fetcher_limits_implicit_robots_txt_response_size(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": [FakeResponse(200, b"x" * 12)],
                "https://example.com/feed.xml": [FakeResponse(200, b"should not be fetched")],
            }
        )
        fetcher = WebFetcher(
            policy=FetchPolicy(max_response_bytes=10),
            opener=opener,
            resolver=public_resolver,
        )

        with self.assertRaises(ResponseTooLargeError):
            fetcher.fetch("https://example.com/feed.xml")

        requested_urls = [request[0] for request in opener.requests]
        self.assertEqual(requested_urls, ["https://example.com/robots.txt"])

    def test_web_fetcher_closes_implicit_robots_txt_response(self) -> None:
        robots_response = FakeResponse(404, b"")
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": [robots_response],
                "https://example.com/feed.xml": [FakeResponse(200, b"ok")],
            }
        )
        fetcher = WebFetcher(opener=opener, resolver=public_resolver)

        response = fetcher.fetch("https://example.com/feed.xml")

        self.assertEqual(response.body, b"ok")
        self.assertEqual(robots_response.enter_count, 1)
        self.assertEqual(robots_response.exit_count, 1)

    def test_web_fetcher_revalidates_redirect_target_before_fetching_it(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": [FakeResponse(404, b"")],
                "https://example.com/feed.xml": [
                    FakeResponse(
                        302,
                        b"",
                        headers={"Location": "https://169.254.169.254/latest/meta-data/"},
                    )
                ],
                "https://169.254.169.254/robots.txt": [FakeResponse(404, b"")],
                "https://169.254.169.254/latest/meta-data/": [FakeResponse(200, b"should not be fetched")],
            }
        )
        fetcher = WebFetcher(opener=opener, resolver=public_resolver)

        with self.assertRaises(UnsafeUrlError):
            fetcher.fetch("https://example.com/feed.xml")

        requested_urls = [request[0] for request in opener.requests]
        self.assertEqual(
            requested_urls,
            [
                "https://example.com/robots.txt",
                "https://example.com/feed.xml",
            ],
        )


if __name__ == "__main__":
    unittest.main()
