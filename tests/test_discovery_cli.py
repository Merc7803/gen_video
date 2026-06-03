from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from crawling_agent.domain import Source
from crawling_agent.ingestion.discovery import DiscoveryReport
from crawling_agent.ingestion.discovery_cli import run_discovery


class DiscoveryCliTests(unittest.TestCase):
    def test_powershell_script_invokes_discovery_cli_module(self) -> None:
        script = Path("scripts/run-discovery.ps1").read_text(encoding="utf-8")

        self.assertIn("-m crawling_agent.ingestion.discovery_cli", script)
        self.assertIn("data\\discovery-reports\\latest.json", script)

    def test_run_discovery_loads_sources_and_writes_latest_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            sources_path = tmp_path / "sources.json"
            output_path = tmp_path / "latest.json"
            sources_path.write_text(
                """{
                  "sources": [{
                    "id": "gdelt1",
                    "name": "GDELT",
                    "type": "gdelt",
                    "query": "AI",
                    "enabled": true
                  }]
                }""",
                encoding="utf-8",
            )
            report = DiscoveryReport(
                source_id="openai-news",
                source_url="https://openai.com/news/rss.xml",
                checked_at="2026-06-03T00:00:00+00:00",
            )

            with patch("crawling_agent.ingestion.discovery_cli.load_sources") as load_sources:
                with patch("crawling_agent.ingestion.discovery_cli.DiscoveryAdapter") as adapter_type:
                    load_sources.return_value = [
                        Source(
                            id="openai-news",
                            name="OpenAI News",
                            type="rss",
                            url="https://openai.com/news/rss.xml",
                        ),
                        Source(id="gdelt1", name="GDELT", type="gdelt"),
                    ]
                    adapter_type.return_value.discover.return_value = report

                    exit_code = run_discovery(sources_path, output_path)

            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(exit_code, 0)
            self.assertEqual(payload["sources"][0]["source_id"], "openai-news")
            adapter_type.return_value.discover.assert_called_once()


if __name__ == "__main__":
    unittest.main()
