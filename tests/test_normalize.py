import unittest
from datetime import datetime, timezone

from crawling_agent.extraction import canonicalize_url, content_hash, parse_datetime


class NormalizeTests(unittest.TestCase):
    def test_canonicalize_url_removes_tracking_and_www(self):
        result = canonicalize_url("HTTPS://www.Example.com/path/?utm_source=x&b=2&a=1#section")
        self.assertEqual(result, "https://example.com/path?a=1&b=2")

    def test_content_hash_is_stable(self):
        published = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(content_hash("Hello", published, "src"), content_hash(" hello ", published, "src"))

    def test_parse_datetime_iso(self):
        self.assertEqual(parse_datetime("2026-01-01T10:00:00Z").tzinfo, timezone.utc)


if __name__ == "__main__":
    unittest.main()
