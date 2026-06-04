from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "scene-plan.schema.json"


def script_draft_fixture() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "script_id": "script_mvp_latest",
        "language": "vi",
        "target_duration_sec": 60,
        "hook": "Ba tin Speech AI và Conversational AI đáng chú ý hôm nay.",
        "sections": [
            {
                "section_id": "section_1",
                "story_id": "story_1",
                "headline": "Speech AI có bản cập nhật mới",
                "narration": "Tin thứ 1: Speech AI có bản cập nhật mới.",
                "claims_ref": ["claim_1"],
                "citations": [
                    {
                        "url": "https://example.com/speech-ai-news",
                        "source_id": "example-source",
                        "title": "Speech AI update",
                    }
                ],
            },
            {
                "section_id": "section_2",
                "story_id": "story_2",
                "headline": "Conversational AI cải thiện phản hồi",
                "narration": "Tin thứ 2: Conversational AI cải thiện phản hồi.",
                "claims_ref": ["claim_2"],
                "citations": [
                    {
                        "url": "https://example.com/conversation-ai-news",
                        "source_id": "example-source-2",
                        "title": "Conversational AI update",
                    }
                ],
            },
        ],
        "closing": "Theo dõi để cập nhật tin AI mới mỗi ngày.",
        "source_links": [
            "https://example.com/speech-ai-news",
            "https://example.com/conversation-ai-news",
        ],
    }


class ScenePlanGeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def assert_valid_scene_plan(self, payload: dict[str, Any]) -> None:
        errors = list(self.validator.iter_errors(payload))
        self.assertEqual([], errors)

    def test_generates_scene_plan_from_script_draft_with_hook_sources_and_outro(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan.mjs"
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertEqual(
            "node scripts/generate-scene-plan.mjs",
            package_json["scripts"]["mvp:generate-scene-plan"],
        )
        self.assertTrue(generator_script.is_file())
        self.assertIn(
            '- [x] Tạo generator `ScenePlan` từ `data/script-drafts/latest.json`',
            readme,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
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

        self.assert_valid_scene_plan(payload)
        self.assertEqual("scene_plan_mvp_latest", payload["scene_plan_id"])
        self.assertEqual("script_mvp_latest", payload["script_id"])
        self.assertEqual(
            {"aspect_ratio": "9:16", "width": 1080, "height": 1920, "fps": 30},
            payload["video_format"],
        )
        self.assertEqual(["hook_card", "article_source_card", "article_source_card", "outro_card"], [
            scene["visual_type"] for scene in payload["scenes"]
        ])
        self.assertEqual((0, 5), (payload["scenes"][0]["start_sec"], payload["scenes"][0]["end_sec"]))
        self.assertEqual((5, 30), (payload["scenes"][1]["start_sec"], payload["scenes"][1]["end_sec"]))
        self.assertEqual((30, 55), (payload["scenes"][2]["start_sec"], payload["scenes"][2]["end_sec"]))
        self.assertEqual((55, 60), (payload["scenes"][3]["start_sec"], payload["scenes"][3]["end_sec"]))
        self.assertIsNone(payload["scenes"][0]["source_card"])
        self.assertIsNone(payload["scenes"][3]["source_card"])
        self.assertEqual("Nguồn: example-source", payload["scenes"][1]["source_card"]["label"])
        self.assertEqual(["claim_1"], payload["scenes"][1]["claims_ref"])

    def test_generator_fails_when_factual_section_has_no_citation(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan.mjs"
        payload = script_draft_fixture()
        payload["sections"][0]["citations"] = []

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            script_path.write_text(json.dumps(payload), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("section_1", result.stderr)


if __name__ == "__main__":
    unittest.main()
