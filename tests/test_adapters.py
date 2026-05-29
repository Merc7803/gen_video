import unittest

from crawling_agent.domain import Source
from crawling_agent.ingestion.gdelt import parse_gdelt_payload
from crawling_agent.ingestion.rss import parse_rss_bytes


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


if __name__ == "__main__":
    unittest.main()
