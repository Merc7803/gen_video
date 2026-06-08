from __future__ import annotations

import json
import unittest
from pathlib import Path

from crawling_agent.config import load_sources


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class MVPSourcePruningTests(unittest.TestCase):
    def test_voice_focused_sources_have_priority_metadata(self) -> None:
        sources = {source.id: source for source in load_sources(PROJECT_ROOT / "config" / "sources.example.yaml")}

        for source_id in ("openai-news", "aws-polly", "deepgram-blog"):
            with self.subTest(source_id=source_id):
                self.assertTrue(sources[source_id].enabled)
                self.assertEqual("high", sources[source_id].metadata["priority"])
                self.assertEqual("focused_voice_ai", sources[source_id].metadata["noise_profile"])
                self.assertTrue(sources[source_id].metadata["mvp_enabled"])

    def test_noisy_or_robots_blocked_sources_are_disabled_for_voice_focused_mvp(self) -> None:
        sources = {source.id: source for source in load_sources(PROJECT_ROOT / "config" / "sources.example.yaml")}

        for source_id in (
            "arxiv-cs-cl",
            "techcrunch-ai",
            "venturebeat-ai",
            "voicebot-ai",
            "hugging-face-blog",
            "reddit-local-llama",
            "reddit-machine-learning",
        ):
            with self.subTest(source_id=source_id):
                self.assertFalse(sources[source_id].enabled)
                self.assertFalse(sources[source_id].metadata["mvp_enabled"])
                self.assertTrue(sources[source_id].metadata["disabled_reason"])

    def test_backfill_script_runs_worker_in_backfill_mode(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))

        self.assertEqual(
            "venv\\Scripts\\python.exe -m crawling_agent.worker --once --backfill",
            package_json["scripts"]["ingestion:backfill"],
        )


if __name__ == "__main__":
    unittest.main()
