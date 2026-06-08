from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class SubtitleOverflowReportTests(unittest.TestCase):
    def test_reports_scene_level_subtitle_overflow_without_failing_pipeline(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        report_script = PROJECT_ROOT / "scripts" / "check-subtitle-overflow.mjs"

        self.assertEqual(
            "node scripts/check-subtitle-overflow.mjs --report-output data/voice-renders/subtitle-overflow-report.md",
            package_json["scripts"]["subtitles:check-overflow"],
        )
        self.assertTrue(report_script.is_file())

        scene_plan = {
            "schema_version": "1",
            "scene_plan_id": "scene_plan_mvp_v3_latest",
            "script_id": "script_mvp_latest",
            "scenes": [
                {
                    "scene_id": "scene_1",
                    "section_id": "hook",
                    "start_sec": 0,
                    "end_sec": 4,
                    "subtitle_text": "Short hook.",
                },
                {
                    "scene_id": "scene_2",
                    "section_id": "section_1",
                    "start_sec": 4,
                    "end_sec": 8,
                    "subtitle_text": "Long section.",
                },
            ],
        }
        srt = "\n\n".join(
            [
                "1\n00:00:00,000 --> 00:00:02,000\nShort hook.",
                (
                    "2\n00:00:04,000 --> 00:00:08,000\n"
                    "This subtitle cue is intentionally very long and should be reported because it would "
                    "take too much visual space in a short vertical scene."
                ),
            ]
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            scene_plan_path = temp_path / "scene-plan.json"
            srt_path = temp_path / "latest.srt"
            report_path = temp_path / "subtitle-overflow-report.md"
            scene_plan_path.write_text(json.dumps(scene_plan), encoding="utf-8")
            srt_path.write_text(f"{srt}\n", encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(report_script),
                    "--scene-plan",
                    str(scene_plan_path),
                    "--srt",
                    str(srt_path),
                    "--report-output",
                    str(report_path),
                    "--max-cue-chars",
                    "70",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            report = report_path.read_text(encoding="utf-8")

        self.assertIn("# Subtitle Overflow Report", report)
        self.assertIn("status: warning", report)
        self.assertIn("scene_2", report)
        self.assertIn("cue too long", report)
        self.assertNotIn("scene_1 | warning", report)


if __name__ == "__main__":
    unittest.main()
