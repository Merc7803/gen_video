from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import yaml

from crawling_agent.config.sources import load_sources


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_SOURCES = ROOT / "config" / "sources.example.yaml"


def _load_example_sources() -> list[dict]:
    data = yaml.safe_load(EXAMPLE_SOURCES.read_text(encoding="utf-8"))
    return list(data["sources"])


class GDELTSourcesTestCase(unittest.TestCase):
    def test_example_config_splits_gdelt_into_speech_and_conversation_sources(self) -> None:
        gdelt_sources = [source for source in _load_example_sources() if source.get("type") == "gdelt"]

        self.assertEqual(
            ["gdelt-speech-ai", "gdelt-conversational-ai"],
            [source["id"] for source in gdelt_sources],
        )

    def test_example_config_uses_high_recall_topic_queries(self) -> None:
        sources = {source["id"]: source for source in _load_example_sources() if source.get("type") == "gdelt"}

        speech_query = sources["gdelt-speech-ai"]["query"].lower()
        conversation_query = sources["gdelt-conversational-ai"]["query"].lower()

        self.assertLessEqual(len(speech_query), 110)
        self.assertLessEqual(len(conversation_query), 110)
        self.assertIn("speech recognition", speech_query)
        self.assertIn("text-to-speech", speech_query)
        self.assertIn("voice cloning", speech_query)
        self.assertIn("conversational ai", conversation_query)
        self.assertIn("voice agent", conversation_query)
        self.assertIn("voice assistant", conversation_query)

    def test_example_config_removes_broad_ai_technology_gdelt_source(self) -> None:
        source_ids = {source.get("id") for source in _load_example_sources()}

        self.assertNotIn("gdelt_ai_tech", source_ids)

    def test_loader_preserves_gdelt_query_and_runtime_metadata(self) -> None:
        config = """
sources:
  - id: gdelt-speech-ai
    name: GDELT Speech AI
    type: gdelt
    query: '("speech AI" OR "voice AI")'
    enabled: true
    max_records: 10
    retries: 2
    backoff_seconds: 20
    tags: ["gdelt", "speech_ai"]
    language: en
"""
        with TemporaryDirectory() as temp_dir:
            sources_path = Path(temp_dir) / "sources.yaml"
            sources_path.write_text(config, encoding="utf-8")

            source = load_sources(sources_path)[0]

        self.assertEqual("gdelt-speech-ai", source.id)
        self.assertEqual("gdelt", source.type)
        self.assertEqual('("speech AI" OR "voice AI")', source.query)
        self.assertEqual(["gdelt", "speech_ai"], source.tags)
        self.assertEqual(10, source.metadata["max_records"])
        self.assertEqual(2, source.metadata["retries"])
        self.assertEqual(20, source.metadata["backoff_seconds"])


if __name__ == "__main__":
    unittest.main()
