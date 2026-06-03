from __future__ import annotations

import json
import socket
import tempfile
import unittest
from pathlib import Path

from crawling_agent.domain import Source
from crawling_agent.ingestion.discovery import (
    DiscoveryAdapter,
    parse_feed_links_from_html,
    parse_robots_sitemaps,
    parse_sitemap_xml,
    write_discovery_report,
)


class FakeResponse:
    def __init__(self, status: int, body: bytes, headers: dict[str, str] | None = None):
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
    def __init__(self, responses: dict[str, FakeResponse]):
        self.responses = responses
        self.requested_urls: list[str] = []

    def open(self, request, timeout):
        self.requested_urls.append(request.full_url)
        response = self.responses.get(request.full_url)
        if response is None:
            raise OSError(f"unexpected request: {request.full_url}")
        return response


def public_resolver(host: str, port: int):
    return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", port))]


class DiscoveryTests(unittest.TestCase):
    def test_parses_robots_sitemaps(self) -> None:
        sitemaps = parse_robots_sitemaps(
            """
            User-agent: *
            Sitemap: https://example.com/sitemap.xml
            Sitemap: https://example.com/news-sitemap.xml
            """
        )

        self.assertEqual(
            sitemaps,
            [
                "https://example.com/sitemap.xml",
                "https://example.com/news-sitemap.xml",
            ],
        )

    def test_parses_sitemap_urlset_and_index(self) -> None:
        urlset = parse_sitemap_xml(
            b"""<?xml version="1.0"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url>
                <loc>https://example.com/news/one</loc>
                <lastmod>2026-06-01T00:00:00Z</lastmod>
              </url>
            </urlset>""",
            discovered_from="https://example.com/sitemap.xml",
        )
        index = parse_sitemap_xml(
            b"""<?xml version="1.0"?>
            <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <sitemap>
                <loc>https://example.com/news-sitemap.xml</loc>
                <lastmod>2026-06-02T00:00:00Z</lastmod>
              </sitemap>
            </sitemapindex>""",
            discovered_from="https://example.com/sitemap.xml",
        )

        self.assertEqual(urlset.kind, "urlset")
        self.assertEqual(urlset.urls[0].url, "https://example.com/news/one")
        self.assertEqual(urlset.urls[0].lastmod, "2026-06-01T00:00:00Z")
        self.assertEqual(index.kind, "sitemapindex")
        self.assertEqual(index.sitemaps[0].url, "https://example.com/news-sitemap.xml")

    def test_parses_rss_and_atom_links_from_html(self) -> None:
        feeds = parse_feed_links_from_html(
            b"""<html><head>
              <link rel="alternate" type="application/rss+xml" href="/rss.xml">
              <link rel="alternate" type="application/atom+xml" href="https://feeds.example.com/atom.xml">
              <link rel="stylesheet" href="/style.css">
            </head></html>""",
            base_url="https://example.com/",
        )

        self.assertEqual(
            [feed.url for feed in feeds],
            ["https://example.com/rss.xml", "https://feeds.example.com/atom.xml"],
        )

    def test_discovers_feeds_sitemaps_and_writes_json_report(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": FakeResponse(
                    200,
                    b"Sitemap: https://example.com/sitemap.xml\n",
                ),
                "https://example.com/sitemap.xml": FakeResponse(
                    200,
                    b"""<?xml version="1.0"?>
                    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                      <url><loc>https://example.com/news/one</loc><lastmod>2026-06-01</lastmod></url>
                      <url><loc>https://example.com/news/two</loc></url>
                      <url><loc>https://example.com/news/three</loc></url>
                    </urlset>""",
                ),
                "https://example.com/": FakeResponse(
                    200,
                    b"""<html><head>
                    <link rel="alternate" type="application/rss+xml" href="/feed.xml">
                    </head></html>""",
                ),
            }
        )
        adapter = DiscoveryAdapter(
            opener=opener,
            resolver=public_resolver,
            max_urls_per_sitemap=2,
        )
        source = Source(
            id="example",
            name="Example",
            type="rss",
            url="https://example.com/feed.xml",
        )

        report = adapter.discover(source)

        self.assertEqual([feed.url for feed in report.feeds], ["https://example.com/feed.xml"])
        self.assertEqual([sitemap.url for sitemap in report.sitemaps], ["https://example.com/sitemap.xml"])
        self.assertEqual(
            [item.url for item in report.sample_article_urls],
            ["https://example.com/news/one", "https://example.com/news/two"],
        )
        self.assertEqual(report.warnings, [])

        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "latest.json"
            write_discovery_report([report], output_path)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(payload["sources"][0]["source_id"], "example")
        self.assertEqual(payload["sources"][0]["sample_article_urls"][0]["lastmod"], "2026-06-01")

    def test_skips_unsafe_discovered_article_urls_with_warning(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": FakeResponse(404, b""),
                "https://example.com/sitemap.xml": FakeResponse(
                    200,
                    b"""<?xml version="1.0"?>
                    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                      <url><loc>https://169.254.169.254/latest/meta-data/</loc></url>
                    </urlset>""",
                ),
                "https://example.com/": FakeResponse(200, b"<html><head></head></html>"),
            }
        )
        adapter = DiscoveryAdapter(opener=opener, resolver=public_resolver)
        source = Source(id="example", name="Example", type="rss", url="https://example.com/feed.xml")

        report = adapter.discover(source)

        self.assertEqual(report.sample_article_urls, [])
        self.assertIn("unsafe discovered article URL", report.warnings[0])

    def test_skips_sitemap_disallowed_by_robots_txt(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": FakeResponse(
                    200,
                    b"""
                    User-agent: *
                    Disallow: /sitemap.xml
                    """,
                ),
                "https://example.com/sitemap.xml": FakeResponse(
                    200,
                    b"""<?xml version="1.0"?>
                    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                      <url><loc>https://example.com/news/one</loc></url>
                    </urlset>""",
                ),
                "https://example.com/": FakeResponse(200, b"<html><head></head></html>"),
            }
        )
        adapter = DiscoveryAdapter(opener=opener, resolver=public_resolver)
        source = Source(id="example", name="Example", type="rss", url="https://example.com/feed.xml")

        report = adapter.discover(source)

        self.assertEqual(report.sitemaps, [])
        self.assertEqual(report.sample_article_urls, [])
        self.assertIn("robots.txt disallows fetch", report.warnings[0])
        self.assertNotIn("https://example.com/sitemap.xml", opener.requested_urls)

    def test_malformed_sitemap_is_reported_as_warning_without_failing_discovery(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": FakeResponse(
                    200,
                    b"Sitemap: https://example.com/sitemap.xml\n",
                ),
                "https://example.com/sitemap.xml": FakeResponse(200, b"not xml <"),
                "https://example.com/": FakeResponse(200, b"<html><head></head></html>"),
            }
        )
        adapter = DiscoveryAdapter(opener=opener, resolver=public_resolver)
        source = Source(id="example", name="Example", type="rss", url="https://example.com/feed.xml")

        report = adapter.discover(source)

        self.assertEqual(report.sample_article_urls, [])
        self.assertIn("unable to parse sitemap", report.warnings[0])

    def test_oversized_sitemap_response_is_reported_as_warning(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": FakeResponse(
                    200,
                    b"Sitemap: https://example.com/sitemap.xml\n",
                ),
                "https://example.com/sitemap.xml": FakeResponse(200, b"x" * 12),
                "https://example.com/": FakeResponse(200, b"<html><head></head></html>"),
            }
        )
        adapter = DiscoveryAdapter(
            opener=opener,
            resolver=public_resolver,
            max_response_bytes=10,
        )
        source = Source(id="example", name="Example", type="rss", url="https://example.com/feed.xml")

        report = adapter.discover(source)

        self.assertEqual(report.sample_article_urls, [])
        self.assertIn("response exceeds max_response_bytes", report.warnings[0])

    def test_xml_entities_are_reported_as_warning_without_failing_discovery(self) -> None:
        opener = FakeOpener(
            {
                "https://example.com/robots.txt": FakeResponse(
                    200,
                    b"Sitemap: https://example.com/sitemap.xml\n",
                ),
                "https://example.com/sitemap.xml": FakeResponse(
                    200,
                    b"""<?xml version="1.0"?>
                    <!DOCTYPE urlset [<!ENTITY example "https://example.com/news/one">]>
                    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                      <url><loc>&example;</loc></url>
                    </urlset>""",
                ),
                "https://example.com/": FakeResponse(200, b"<html><head></head></html>"),
            }
        )
        adapter = DiscoveryAdapter(opener=opener, resolver=public_resolver)
        source = Source(id="example", name="Example", type="rss", url="https://example.com/feed.xml")

        report = adapter.discover(source)

        self.assertEqual(report.sample_article_urls, [])
        self.assertIn("unable to parse sitemap", report.warnings[0])


if __name__ == "__main__":
    unittest.main()
