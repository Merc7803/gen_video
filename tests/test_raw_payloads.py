from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from crawling_agent.domain import Source
from crawling_agent.ingestion.base import RawPayloadContext
from crawling_agent.ingestion.discovery import DiscoveryAdapter
from crawling_agent.ingestion.fetch import ResponseTooLargeError
from crawling_agent.ingestion.gdelt import GDELTAdapter
from crawling_agent.ingestion.rss import RSSAdapter
from crawling_agent.storage import Repository, connect, initialize_database
from crawling_agent.storage.object_store import LocalObjectStore


class FakeResponse:
    def __init__(self, url: str, status: int, body: bytes, headers: dict[str, str] | None = None):
        self.url = url
        self.status = status
        self._body = body
        self._headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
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
    def __init__(self, responses):
        self.responses = list(responses)
        self.requested_urls: list[str] = []
        self.timeouts: list[float] = []
        self.user_agents: list[str] = []

    def open(self, request, timeout):
        self.requested_urls.append(request.full_url)
        self.timeouts.append(timeout)
        self.user_agents.append(request.headers.get("User-agent", ""))
        if not self.responses:
            raise AssertionError("unexpected request")
        return self.responses.pop(0)


class RawPayloadTests(unittest.TestCase):
    def test_local_object_store_writes_bytes_and_returns_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = LocalObjectStore(Path(tmp))

            result = store.put(
                b"<rss></rss>",
                source_id="openai/news",
                payload_type="feed",
                run_id="run-1",
                content_type="application/rss+xml",
                url="https://example.com/feed.xml",
            )

            saved_path = Path(tmp) / result.object_key
            self.assertTrue(saved_path.exists())
            self.assertEqual(saved_path.read_bytes(), b"<rss></rss>")
            self.assertEqual(result.byte_size, 11)
            self.assertEqual(result.storage_backend, "local")
            self.assertEqual(result.content_type, "application/rss+xml")
            self.assertNotIn("openai/news", result.object_key)
            self.assertTrue(result.sha256)

    def test_repository_persists_raw_payload_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([Source(id="src", name="Source", type="rss", url="https://example.com/feed")])
                repo.create_run("run1", 1)

                payload_id = repo.insert_raw_payload(
                    run_id="run1",
                    source_id="src",
                    payload_type="feed",
                    url="https://example.com/feed",
                    object_key="raw-payloads/run1/src/feed.xml",
                    content_type="application/rss+xml",
                    sha256="abc123",
                    byte_size=42,
                    storage_backend="local",
                )

                manifests = repo.list_raw_payloads("run1")
                self.assertEqual(payload_id, 1)
                self.assertEqual(len(manifests), 1)
                self.assertEqual(manifests[0]["source_id"], "src")
                self.assertEqual(manifests[0]["payload_type"], "feed")
                self.assertEqual(manifests[0]["object_key"], "raw-payloads/run1/src/feed.xml")

    def test_rss_adapter_records_raw_feed_payload(self) -> None:
        calls: list[dict[str, object]] = []
        opener = FakeOpener(
            [
                FakeResponse("https://example.com/robots.txt", 404, b""),
                FakeResponse(
                    "https://example.com/feed.xml",
                    200,
                    b"""<?xml version="1.0"?><rss><channel><item><title>AI</title><link>https://example.com/a</link></item></channel></rss>""",
                ),
            ]
        )
        adapter = RSSAdapter(
            opener=opener,
            resolver=lambda host, port: [(None, None, None, "", ("93.184.216.34", port))],
        )

        adapter.fetch(
            Source(id="src", name="Source", type="rss", url="https://example.com/feed.xml"),
            RawPayloadContext(run_id="run1", record=lambda **kwargs: calls.append(kwargs)),
        )

        self.assertEqual(calls[0]["payload_type"], "feed")
        self.assertEqual(calls[0]["content_type"], "application/rss+xml")
        self.assertEqual(calls[0]["source_id"], "src")

    def test_gdelt_adapter_records_raw_json_payload(self) -> None:
        calls: list[dict[str, object]] = []
        opener = FakeOpener(
            [
                FakeResponse("https://api.gdeltproject.org/robots.txt", 404, b""),
                FakeResponse(
                    "https://api.gdeltproject.org/api/v2/doc/doc",
                    200,
                    b'{"articles":[{"title":"AI","url":"https://example.com/a"}]}',
                ),
            ]
        )
        adapter = GDELTAdapter(
            timeout_seconds=7,
            user_agent="TestAgent/1.0",
            opener=opener,
            resolver=lambda host, port: [(None, None, None, "", ("93.184.216.34", port))],
        )

        adapter.fetch(
            Source(id="gdelt", name="GDELT", type="gdelt", query="AI"),
            RawPayloadContext(run_id="run1", record=lambda **kwargs: calls.append(kwargs)),
        )

        self.assertEqual(calls[0]["payload_type"], "gdelt_json")
        self.assertEqual(calls[0]["content_type"], "application/json")
        self.assertEqual(calls[0]["body"], b'{"articles":[{"title":"AI","url":"https://example.com/a"}]}')
        self.assertEqual(opener.timeouts, [7, 7])
        self.assertEqual(opener.user_agents, ["TestAgent/1.0", "TestAgent/1.0"])

    def test_gdelt_adapter_rejects_oversized_response_before_recording_raw_payload(self) -> None:
        calls: list[dict[str, object]] = []
        opener = FakeOpener(
            [
                FakeResponse("https://api.gdeltproject.org/robots.txt", 404, b""),
                FakeResponse("https://api.gdeltproject.org/api/v2/doc/doc", 200, b'{"articles":[]}' + b" " * 10),
            ]
        )
        adapter = GDELTAdapter(
            max_response_bytes=8,
            opener=opener,
            resolver=lambda host, port: [(None, None, None, "", ("93.184.216.34", port))],
        )

        with self.assertRaises(ResponseTooLargeError):
            adapter.fetch(
                Source(id="gdelt", name="GDELT", type="gdelt", query="AI"),
                RawPayloadContext(run_id="run1", record=lambda **kwargs: calls.append(kwargs)),
            )

        self.assertEqual(calls, [])

    def test_discovery_adapter_records_raw_html_payload(self) -> None:
        calls: list[dict[str, object]] = []
        opener = FakeOpener(
            [
                FakeResponse("https://example.com/robots.txt", 404, b""),
                FakeResponse("https://example.com/sitemap.xml", 404, b""),
                FakeResponse(
                    "https://example.com/",
                    200,
                    b"""<html><head><link rel="alternate" type="application/rss+xml" href="/rss.xml"></head></html>""",
                ),
            ]
        )
        adapter = DiscoveryAdapter(opener=opener, resolver=lambda host, port: [(None, None, None, "", ("93.184.216.34", port))])

        adapter.discover(
            Source(id="src", name="Source", type="rss", url="https://example.com/feed.xml"),
            RawPayloadContext(run_id="run1", record=lambda **kwargs: calls.append(kwargs)),
        )

        self.assertIn("discovery_html", [call["payload_type"] for call in calls])


if __name__ == "__main__":
    unittest.main()
