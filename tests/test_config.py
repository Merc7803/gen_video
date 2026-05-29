import tempfile
import unittest
from pathlib import Path

from crawling_agent.config import load_sources


class ConfigTests(unittest.TestCase):
    def test_load_sources_from_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.json"
            path.write_text(
                '{"sources":[{"id":"rss1","name":"RSS 1","type":"rss","url":"https://example.com/feed","enabled":true,"tags":["ai"]}]}',
                encoding="utf-8",
            )
            sources = load_sources(path)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].id, "rss1")
        self.assertEqual(sources[0].tags, ["ai"])


if __name__ == "__main__":
    unittest.main()
