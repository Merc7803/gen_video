import unittest
from unittest.mock import patch

from crawling_agent.domain import Source
from crawling_agent.ingestion.fetch import RobotsDisallowedError
from crawling_agent.ingestion.gdelt import parse_gdelt_payload
from crawling_agent.ingestion.rss import RSSAdapter, parse_rss_bytes
from crawling_agent.ingestion.url_safety import UnsafeUrlError


class FakeResponse:
    def __init__(self, url, status, body=b"", headers=None):
        self.url = url
        self.status = status
        self._body = body
        self._headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self, size=None):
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
        self.requested_urls = []

    def open(self, request, timeout):
        self.requested_urls.append(request.full_url)
        if not self.responses:
            raise AssertionError("unexpected request")
        return self.responses.pop(0)


class AdapterTests(unittest.TestCase):
    def test_parse_rss_bytes(self):
        source = Source(id="rss", name="RSS", type="rss", tags=["ai"], language="en")
        payload = b"""<?xml version="1.0"?>
        <rss><channel><item>
          <title>AI News</title>
          <link>https://example.com/ai?utm_source=test</link>
          <pubDate>Wed, 01 Jan 2026 10:00:00 GMT</pubDate>
          <description>Summary</description>
        </item></channel></rss>"""
        candidates = parse_rss_bytes(payload, source)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].canonical_url, "https://example.com/ai")

    def test_parse_gdelt_payload(self):
        source = Source(id="gdelt", name="GDELT", type="gdelt", query="AI", tags=["ai"])
        candidates = parse_gdelt_payload(
            {"articles": [{"title": "AI Story", "url": "https://example.com/story", "seendate": "20260101T100000Z"}]},
            source,
        )
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0].source_id, "gdelt")

    def test_rss_adapter_validates_each_redirect_before_following(self):
        opener = FakeOpener(
            [
                FakeResponse("https://example.com/robots.txt", 404),
                FakeResponse(
                    "https://example.com/feed.xml",
                    302,
                    headers={"Location": "https://feeds.example.com/rss.xml"},
                ),
                FakeResponse("https://feeds.example.com/robots.txt", 404),
                FakeResponse(
                    "https://feeds.example.com/rss.xml",
                    200,
                    b"""<?xml version="1.0"?>
                    <rss><channel><item>
                      <title>AI News</title>
                      <link>https://example.com/ai</link>
                    </item></channel></rss>""",
                ),
            ]
        )
        adapter = RSSAdapter(
            opener=opener,
            resolver=lambda host, port: [(None, None, None, "", ("93.184.216.34", port))],
        )
        source = Source(
            id="openai-news",
            name="OpenAI News",
            type="rss",
            url="https://example.com/feed.xml",
        )

        candidates = adapter.fetch(source)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(
            opener.requested_urls,
            [
                "https://example.com/robots.txt",
                "https://example.com/feed.xml",
                "https://feeds.example.com/robots.txt",
                "https://feeds.example.com/rss.xml",
            ],
        )

    def test_rss_adapter_rejects_redirect_to_unsafe_url(self):
        opener = FakeOpener(
            [
                FakeResponse("https://example.com/robots.txt", 404),
                FakeResponse(
                    "https://example.com/feed.xml",
                    302,
                    headers={"Location": "https://169.254.169.254/latest/meta-data/"},
                ),
            ]
        )
        adapter = RSSAdapter(
            opener=opener,
            resolver=lambda host, port: [(None, None, None, "", ("93.184.216.34", port))],
        )
        source = Source(
            id="openai-news",
            name="OpenAI News",
            type="rss",
            url="https://example.com/feed.xml",
        )

        with self.assertRaises(UnsafeUrlError):
            adapter.fetch(source)

    def test_rss_adapter_rejects_urls_disallowed_by_robots_txt(self):
        opener = FakeOpener(
            [
                FakeResponse(
                    "https://example.com/robots.txt",
                    200,
                    b"""
                    User-agent: *
                    Disallow: /feed.xml
                    """,
                ),
                FakeResponse("https://example.com/feed.xml", 200, b"should not be fetched"),
            ]
        )
        adapter = RSSAdapter(
            opener=opener,
            resolver=lambda host, port: [(None, None, None, "", ("93.184.216.34", port))],
        )
        source = Source(
            id="openai-news",
            name="OpenAI News",
            type="rss",
            url="https://example.com/feed.xml",
        )

        with self.assertRaises(RobotsDisallowedError):
            adapter.fetch(source)

        self.assertEqual(opener.requested_urls, ["https://example.com/robots.txt"])

    def test_feedparser_bozo_metadata_is_preserved_when_entries_exist(self):
        class ParsedFeed:
            bozo = True
            bozo_exception = ValueError("bad feed")
            entries = [
                {
                    "title": "AI News",
                    "link": "https://example.com/ai",
                    "summary": "Summary",
                    "id": "entry-1",
                }
            ]

        source = Source(id="rss", name="RSS", type="rss", tags=["speech_ai"], language="en")

        with patch("feedparser.parse", return_value=ParsedFeed()):
            candidates = parse_rss_bytes(b"broken but parseable", source)

        self.assertEqual(len(candidates), 1)
        self.assertTrue(candidates[0].raw_metadata["feed_bozo"])
        self.assertIn("bad feed", candidates[0].raw_metadata["feed_bozo_exception"])


if __name__ == "__main__":
    unittest.main()
