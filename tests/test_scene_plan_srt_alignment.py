from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def script_draft_fixture() -> dict:
    return {
        "schema_version": "1",
        "script_id": "script_mvp_latest",
        "language": "vi",
        "target_duration_sec": 60,
        "hook": "Ba tin AI dang chu y hom nay.",
        "sections": [
            {
                "section_id": "section_1",
                "story_id": "story_1",
                "headline": "Speech AI update",
                "narration": "Story one sentence one. Story one sentence two.",
                "claims_ref": ["claim_1"],
                "citations": [
                    {
                        "url": "https://example.com/speech",
                        "source_id": "example-source",
                        "title": "Speech AI update",
                    }
                ],
            },
            {
                "section_id": "section_2",
                "story_id": "story_2",
                "headline": "Conversational AI update",
                "narration": "Story two sentence.",
                "claims_ref": ["claim_2"],
                "citations": [
                    {
                        "url": "https://example.com/conversation",
                        "source_id": "example-source-2",
                        "title": "Conversational AI update",
                    }
                ],
            },
        ],
        "closing": "Closing sentence.",
        "source_links": ["https://example.com/speech", "https://example.com/conversation"],
    }


def scene_plan_fixture() -> dict:
    return {
        "schema_version": "1",
        "scene_plan_id": "scene_plan_mvp_latest",
        "script_id": "script_mvp_latest",
        "video_format": {"aspect_ratio": "9:16", "width": 1080, "height": 1920, "fps": 30},
        "scenes": [
            {"scene_id": "scene_1", "section_id": "hook", "start_sec": 0, "end_sec": 5},
            {"scene_id": "scene_2", "section_id": "section_1", "start_sec": 5, "end_sec": 30},
            {"scene_id": "scene_3", "section_id": "section_2", "start_sec": 30, "end_sec": 55},
            {"scene_id": "scene_4", "section_id": "outro", "start_sec": 55, "end_sec": 60},
        ],
    }


class ScenePlanSrtAlignmentTests(unittest.TestCase):
    def test_aligns_scene_boundaries_to_script_draft_srt_cues(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        align_script = PROJECT_ROOT / "scripts" / "align-scene-plan-to-srt.mjs"

        self.assertEqual(
            "node scripts/align-scene-plan-to-srt.mjs",
            package_json["scripts"]["mvp:align-scene-plan-timing"],
        )
        self.assertTrue(align_script.is_file())

        srt = "\n\n".join(
            [
                "1\n00:00:00,100 --> 00:00:03,000\nBa tin AI dang chu y hom nay.",
                "2\n00:00:03,000 --> 00:00:07,000\nStory one sentence one.",
                "3\n00:00:07,000 --> 00:00:11,500\nStory one sentence two.",
                "4\n00:00:11,500 --> 00:00:15,000\nStory two sentence.",
                "5\n00:00:15,000 --> 00:00:19,200\nClosing sentence.",
            ]
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            script_path = temp_path / "script-draft.json"
            scene_plan_path = temp_path / "scene-plan.json"
            srt_path = temp_path / "latest.srt"
            output_path = temp_path / "aligned-scene-plan.json"

            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            scene_plan_path.write_text(json.dumps(scene_plan_fixture()), encoding="utf-8")
            srt_path.write_text(f"{srt}\n", encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(align_script),
                    "--script-draft",
                    str(script_path),
                    "--scene-plan",
                    str(scene_plan_path),
                    "--srt",
                    str(srt_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        timings = [(scene["start_sec"], scene["end_sec"]) for scene in payload["scenes"]]
        self.assertEqual([(0, 3), (3, 11.5), (11.5, 15), (15, 19.2)], timings)

    def test_aligns_multiple_micro_scenes_from_same_section_to_separate_srt_cues(self) -> None:
        align_script = PROJECT_ROOT / "scripts" / "align-scene-plan-to-srt.mjs"
        scene_plan = scene_plan_fixture()
        scene_plan["scenes"] = [
            {"scene_id": "scene_1", "section_id": "hook", "start_sec": 0, "end_sec": 4},
            {
                "scene_id": "scene_2",
                "section_id": "section_1",
                "start_sec": 4,
                "end_sec": 8,
                "subtitle_text": "Story one sentence one.",
            },
            {
                "scene_id": "scene_3",
                "section_id": "section_1",
                "start_sec": 8,
                "end_sec": 12,
                "subtitle_text": "Story one sentence two.",
            },
            {"scene_id": "scene_4", "section_id": "section_2", "start_sec": 12, "end_sec": 16},
            {"scene_id": "scene_5", "section_id": "outro", "start_sec": 16, "end_sec": 20},
        ]
        srt = "\n\n".join(
            [
                "1\n00:00:00,100 --> 00:00:03,000\nBa tin AI dang chu y hom nay.",
                "2\n00:00:03,000 --> 00:00:07,000\nStory one sentence one.",
                "3\n00:00:07,000 --> 00:00:11,500\nStory one sentence two.",
                "4\n00:00:11,500 --> 00:00:15,000\nStory two sentence.",
                "5\n00:00:15,000 --> 00:00:19,200\nClosing sentence.",
            ]
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            script_path = temp_path / "script-draft.json"
            scene_plan_path = temp_path / "scene-plan.json"
            srt_path = temp_path / "latest.srt"
            output_path = temp_path / "aligned-scene-plan.json"

            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            scene_plan_path.write_text(json.dumps(scene_plan), encoding="utf-8")
            srt_path.write_text(f"{srt}\n", encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(align_script),
                    "--script-draft",
                    str(script_path),
                    "--scene-plan",
                    str(scene_plan_path),
                    "--srt",
                    str(srt_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        timings = [(scene["start_sec"], scene["end_sec"]) for scene in payload["scenes"]]
        self.assertEqual([(0, 3), (3, 7), (7, 11.5), (11.5, 15), (15, 19.2)], timings)

    def test_fails_when_srt_cues_do_not_match_script_segments(self) -> None:
        align_script = PROJECT_ROOT / "scripts" / "align-scene-plan-to-srt.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            script_path = temp_path / "script-draft.json"
            scene_plan_path = temp_path / "scene-plan.json"
            srt_path = temp_path / "latest.srt"
            output_path = temp_path / "aligned-scene-plan.json"

            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            scene_plan_path.write_text(json.dumps(scene_plan_fixture()), encoding="utf-8")
            srt_path.write_text(
                "1\n00:00:00,000 --> 00:00:02,000\nOnly one cue.\n",
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(align_script),
                    "--script-draft",
                    str(script_path),
                    "--scene-plan",
                    str(scene_plan_path),
                    "--srt",
                    str(srt_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("SRT cue count", result.stderr)


if __name__ == "__main__":
    unittest.main()
