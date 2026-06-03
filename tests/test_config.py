import tempfile
import unittest
from pathlib import Path

from crawling_agent.config import load_sources


class ConfigTests(unittest.TestCase):
    def test_loads_rss_source_config_v1_from_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.json"
            path.write_text(
                """{
                  "sources": [{
                    "schema_version": "1",
                    "source_id": "openai-news",
                    "name": "OpenAI News",
                    "url": "https://example.com/feed.xml",
                    "discovery_method": "rss",
                    "language": "en",
                    "topics": ["speech_ai", "conversational_ai"],
                    "tier": "official",
                    "evidence_policy": "claim_source",
                    "status": "active",
                    "notes": "Feed rộng; lọc đúng phạm vi MVP."
                  }]
                }""",
                encoding="utf-8",
            )
            sources = load_sources(path)
        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].id, "openai-news")
        self.assertEqual(sources[0].type, "rss")
        self.assertEqual(sources[0].tags, ["speech_ai", "conversational_ai"])
        self.assertEqual(sources[0].language, "en")
        self.assertEqual(sources[0].metadata["tier"], "official")
        self.assertEqual(sources[0].metadata["evidence_policy"], "claim_source")
        self.assertEqual(sources[0].metadata["status"], "active")

    def test_rejects_legacy_rss_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.json"
            path.write_text(
                '{"sources":[{"id":"rss1","name":"RSS 1","type":"rss","url":"https://example.com/feed","enabled":true,"tags":["ai"]}]}',
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "SourceConfig v1"):
                load_sources(path)

    def test_keeps_legacy_gdelt_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.json"
            path.write_text(
                '{"sources":[{"id":"gdelt1","name":"GDELT 1","type":"gdelt","query":"AI speech","enabled":true,"tags":["speech_ai"]}]}',
                encoding="utf-8",
            )
            sources = load_sources(path)

        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].id, "gdelt1")
        self.assertEqual(sources[0].type, "gdelt")
        self.assertEqual(sources[0].query, "AI speech")

    def test_rejects_rss_source_config_with_unsafe_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sources.json"
            path.write_text(
                """{
                  "sources": [{
                    "schema_version": "1",
                    "source_id": "local-feed",
                    "name": "Local Feed",
                    "url": "https://127.0.0.1/feed.xml",
                    "discovery_method": "rss",
                    "language": "en",
                    "topics": ["speech_ai"],
                    "tier": "official",
                    "evidence_policy": "claim_source",
                    "status": "active"
                  }]
                }""",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "unsafe RSS URL"):
                load_sources(path)


if __name__ == "__main__":
    unittest.main()
