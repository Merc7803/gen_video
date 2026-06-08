from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class MvpV3DryRunTests(unittest.TestCase):
    def test_package_declares_mvp_v3_dry_run_command_and_fixture(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        dry_run_script = PROJECT_ROOT / "scripts" / "mvp-v3-dry-run.mjs"
        fixture_path = PROJECT_ROOT / "fixtures" / "mvp-v3" / "ranked-stories.json"

        self.assertEqual("node scripts/mvp-v3-dry-run.mjs", package_json["scripts"]["mvp:v3:dry-run"])
        self.assertTrue(dry_run_script.is_file())
        self.assertTrue(fixture_path.is_file())

        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        fixture_topics = {story["fixture_type"] for story in fixture["stories"]}
        self.assertEqual(
            {"speech_ai", "voice_focused_conversational_ai", "noise"},
            fixture_topics,
        )
        self.assertIn("- [x] Thêm command `npm run mvp:v3:dry-run`", readme)

    def test_dry_run_avoids_nested_npm_spawn_on_windows(self) -> None:
        dry_run_script = (PROJECT_ROOT / "scripts" / "mvp-v3-dry-run.mjs").read_text(encoding="utf-8")

        self.assertNotIn("npm.cmd", dry_run_script)
        self.assertNotIn("runNpmScript", dry_run_script)
        self.assertIn("crawling_agent.ranking", dry_run_script)

    def test_fixture_dry_run_prints_summary_and_writes_artifacts(self) -> None:
        dry_run_script = PROJECT_ROOT / "scripts" / "mvp-v3-dry-run.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            result = subprocess.run(
                [
                    "node",
                    str(dry_run_script),
                    "--fixture",
                    "--workspace",
                    str(workspace),
                    "--skip-voice",
                    "--skip-render",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            ranked = json.loads((workspace / "ranked-stories" / "latest.json").read_text(encoding="utf-8"))
            script_draft = json.loads((workspace / "script-drafts" / "latest.json").read_text(encoding="utf-8"))
            scene_plan = json.loads((workspace / "scene-plans" / "latest.json").read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("MVP v3 dry-run summary", result.stdout)
        self.assertIn("candidate_count: 3", result.stdout)
        self.assertIn("accepted_count: 2", result.stdout)
        self.assertIn("rejected_count: 1", result.stdout)
        self.assertIn("top_story:", result.stdout)
        self.assertIn("script_sections:", result.stdout)
        self.assertIn("scenes:", result.stdout)
        self.assertIn("duration_seconds:", result.stdout)
        self.assertIn("output_path:", result.stdout)
        self.assertEqual(3, len(ranked["stories"]))
        self.assertGreaterEqual(len(script_draft["sections"]), 1)
        self.assertGreaterEqual(len(scene_plan["scenes"]), 1)

    def test_dry_run_fails_when_script_citation_is_missing_from_ranked_story(self) -> None:
        dry_run_script = PROJECT_ROOT / "scripts" / "mvp-v3-dry-run.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            (workspace / "ranked-stories").mkdir(parents=True)
            (workspace / "script-drafts").mkdir(parents=True)
            (workspace / "scene-plans").mkdir(parents=True)
            (workspace / "ranked-stories" / "latest.json").write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "story_id": "story_voice",
                                "title": "Voice story",
                                "source_id": "source",
                                "url": "https://example.com/original",
                                "citations": [{"url": "https://example.com/original"}],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            (workspace / "script-drafts" / "latest.json").write_text(
                json.dumps(
                    {
                        "script_id": "script_bad",
                        "sections": [
                            {
                                "section_id": "section_1",
                                "claims_ref": ["claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/not-in-ranked",
                                        "source_id": "source",
                                        "title": "Wrong citation",
                                    }
                                ],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (workspace / "scene-plans" / "latest.json").write_text(
                json.dumps(
                    {
                        "scene_plan_id": "scene_bad",
                        "scenes": [
                            {
                                "scene_id": "scene_1",
                                "claims_ref": ["claim_1"],
                                "source_card": {
                                    "label": "Nguồn: source",
                                    "url": "https://example.com/not-in-ranked",
                                    "source_id": "source",
                                    "title": "Wrong citation",
                                },
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(dry_run_script),
                    "--workspace",
                    str(workspace),
                    "--validate-only",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("citation is not present in ranked stories", result.stderr)


if __name__ == "__main__":
    unittest.main()
