from __future__ import annotations

import unittest
from pathlib import Path

from crawling_agent.config import load_sources


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class MVPSourcePruningTests(unittest.TestCase):
    def test_noisy_or_robots_blocked_sources_are_disabled_for_voice_focused_mvp(self) -> None:
        sources = {source.id: source for source in load_sources(PROJECT_ROOT / "config" / "sources.example.yaml")}

        for source_id in (
            "arxiv-cs-cl",
            "hugging-face-blog",
            "reddit-local-llama",
            "reddit-machine-learning",
        ):
            with self.subTest(source_id=source_id):
                self.assertFalse(sources[source_id].enabled)


if __name__ == "__main__":
    unittest.main()
