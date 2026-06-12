from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from crawling_agent.storage import Repository, connect, initialize_database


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

    def test_v2_llm_scene_planner_normalizes_to_schema_with_source_cards(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertEqual(
            "node scripts/generate-scene-plan-llm.mjs --preview-output data/scene-plans/preview.md",
            package_json["scripts"]["mvp:v2:generate-scene-plan"],
        )
        self.assertEqual(
            "node scripts/generate-scene-plan-llm.mjs --preview-output data/scene-plans/preview.md",
            package_json["scripts"]["mvp:v3:generate-scene-plan"],
        )
        self.assertTrue(generator_script.is_file())
        self.assertIn(
            "- [x] Thiết kế prompt tạo `ScenePlan` từ `data/script-drafts/latest.json`",
            readme,
        )
        self.assertIn(
            "- [x] Lưu output vào `data/scene-plans/latest.json`",
            readme,
        )

        llm_response = {
            "scene_plan": {
                "scenes": [
                    {
                        "section_id": "hook",
                        "visual_type": "hook_card",
                        "on_screen_text": ["Bản tin AI giọng nói"],
                        "subtitle_text": "Ba tin Speech AI và Conversational AI đáng chú ý.",
                    },
                    {
                        "section_id": "section_1",
                        "visual_type": "headline_card",
                        "on_screen_text": ["Speech AI có bản cập nhật mới"],
                        "subtitle_text": "Tin thứ 1: Speech AI có bản cập nhật mới.",
                    },
                    {
                        "section_id": "section_2",
                        "on_screen_text": ["Conversational AI cải thiện phản hồi"],
                        "subtitle_text": "Tin thứ 2: Conversational AI cải thiện phản hồi.",
                        "claims_ref": ["claim_2"],
                    },
                    {
                        "section_id": "outro",
                        "visual_type": "outro_card",
                        "on_screen_text": ["Tóm tắt nhanh"],
                        "subtitle_text": "Theo dõi để cập nhật tin AI mới mỗi ngày.",
                    },
                ]
            }
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_scene_plan(payload)
        self.assertEqual("scene_plan_mvp_v4_latest", payload["scene_plan_id"])
        self.assertEqual("script_mvp_latest", payload["script_id"])
        self.assertEqual(["hook_card", "article_source_card", "article_source_card", "outro_card"], [
            scene["visual_type"] for scene in payload["scenes"]
        ])
        self.assertEqual(["claim_1"], payload["scenes"][1]["claims_ref"])
        self.assertEqual(["claim_2"], payload["scenes"][2]["claims_ref"])
        self.assertEqual("Nguồn: example-source", payload["scenes"][1]["source_card"]["label"])
        self.assertEqual("Nguồn: example-source-2", payload["scenes"][2]["source_card"]["label"])

    def test_v2_llm_scene_planner_records_llm_run_artifact(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        llm_response = {
            "scenes": [
                {
                    "section_id": "hook",
                    "visual_type": "hook_card",
                    "on_screen_text": ["Bản tin AI giọng nói"],
                    "subtitle_text": "Ba tin Speech AI đáng chú ý.",
                },
                {
                    "section_id": "section_1",
                    "on_screen_text": ["Speech AI có bản cập nhật mới"],
                    "subtitle_text": "Tin thứ 1: Speech AI có bản cập nhật mới.",
                    "claims_ref": ["claim_1"],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            llm_run_root = Path(temp_dir) / "llm-runs"
            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                    "--llm-run-root",
                    str(llm_run_root),
                    "--llm-run-id",
                    "run-1",
                    "--llm-item-id",
                    "script-1",
                    "--model",
                    "gpt-test",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            artifact = json.loads(
                (llm_run_root / "run-1" / "scene_planner" / "script-1.json").read_text(encoding="utf-8")
            )

        self.assertEqual("scene_planner", artifact["agent"])
        self.assertEqual("gpt-test", artifact["model"])
        self.assertEqual(llm_response, artifact["raw_response"])
        self.assertEqual("script_mvp_latest", artifact["prompt_input"]["script_draft"]["script_id"])
        self.assertEqual({"ok": True, "errors": []}, artifact["validation"])

    def test_v2_llm_scene_planner_records_database_manifest_when_database_is_provided(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        llm_response = {
            "scenes": [
                {
                    "section_id": "section_1",
                    "visual_type": "article_source_card",
                    "headline": "Speech AI",
                    "subtitle": "Tin thứ 1: Speech AI có bản cập nhật mới.",
                }
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "test.sqlite3"
            initialize_database(db_path)
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            llm_run_root = Path(temp_dir) / "llm-runs"
            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                    "--llm-run-root",
                    str(llm_run_root),
                    "--llm-run-id",
                    "run-db",
                    "--llm-item-id",
                    "script-1",
                    "--database",
                    str(db_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            with connect(db_path) as connection:
                latest = Repository(connection).get_latest_llm_run()

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIsNotNone(latest)
        assert latest is not None
        self.assertEqual("run-db", latest["run_id"])
        self.assertEqual("scene_planner", latest["agent"])
        self.assertEqual("script-1", latest["item_id"])
        self.assertTrue(latest["validation_ok"])

    def test_v2_llm_scene_planner_loads_openai_key_from_dotenv(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            script_path = temp_path / "script-draft.json"
            output_path = temp_path / "scene-plan.json"
            stub_path = temp_path / "fetch-stub.mjs"
            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            (temp_path / ".env").write_text(f"{'OPENAI'}_API_KEY=test\n", encoding="utf-8")
            stub_path.write_text(
                """
globalThis.fetch = async (_url, options) => {
  const auth = options?.headers?.Authorization || "";
  if (auth !== "Bearer test") {
    return {
      ok: false,
      status: 401,
      text: async () => `unexpected authorization header: ${auth}`,
    };
  }

  return {
    ok: true,
    json: async () => ({
      output_text: JSON.stringify({
        scenes: [
          {
            section_id: "hook",
            subtitle_text: "Ba tin Speech AI dang chu y.",
            on_screen_text: ["Ban tin AI giong noi"],
          },
          {
            section_id: "section_1",
            subtitle_text: "Tin thu 1: Speech AI co ban cap nhat moi.",
            on_screen_text: ["Speech AI"],
            claims_ref: ["claim_1"],
          },
        ],
      }),
      usage: {},
    }),
  };
};
""",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env.pop("OPENAI_API_KEY", None)

            result = subprocess.run(
                [
                    "node",
                    "--import",
                    stub_path.as_uri(),
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                ],
                cwd=temp_path,
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_scene_plan(payload)
        self.assertEqual("scene_plan_mvp_v4_latest", payload["scene_plan_id"])

    def test_v2_llm_scene_planner_records_failure_artifact_when_validation_fails(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        llm_response = {"scenes": []}

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            llm_run_root = Path(temp_dir) / "llm-runs"
            invalid_script_draft = script_draft_fixture()
            invalid_script_draft["sections"] = []
            script_path.write_text(json.dumps(invalid_script_draft), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                    "--llm-run-root",
                    str(llm_run_root),
                    "--llm-run-id",
                    "run-fail",
                    "--llm-item-id",
                    "script-1",
                    "--model",
                    "gpt-test",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            artifact = json.loads(
                (llm_run_root / "run-fail" / "scene_planner" / "script-1.json").read_text(encoding="utf-8")
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("ScriptDraft has no sections", result.stderr)
        self.assertEqual(llm_response, artifact["raw_response"])
        self.assertIsNone(artifact["normalized_output"])
        self.assertFalse(artifact["validation"]["ok"])
        self.assertIn("ScriptDraft has no sections", "; ".join(artifact["validation"]["errors"]))

    def test_v2_llm_scene_planner_rejects_unknown_claims(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        llm_response = {
            "scenes": [
                {
                    "section_id": "section_1",
                    "subtitle_text": "Tin này dùng claim không có trong ScriptDraft.",
                    "claims_ref": ["claim_from_nowhere"],
                }
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("claim_from_nowhere", result.stderr)
        self.assertIn("not present in ScriptDraft input", result.stderr)

    def test_v2_llm_scene_planner_does_not_cross_assign_section_narration(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        script_draft = script_draft_fixture()
        llm_response = {
            "scenes": [
                {
                    "section_id": "hook",
                    "subtitle_text": "Hook từ LLM.",
                },
                {
                    "section_id": "section_2",
                    "on_screen_text": ["LLM chỉ nhắc tới section 2"],
                    "subtitle_text": "LLM không được gán câu này sang section 1.",
                    "claims_ref": ["claim_2"],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            script_path.write_text(json.dumps(script_draft), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_scene_plan(payload)
        self.assertEqual(script_draft["sections"][0]["narration"], payload["scenes"][1]["subtitle_text"])
        self.assertEqual(script_draft["sections"][1]["narration"], payload["scenes"][2]["subtitle_text"])
        self.assertEqual(["claim_1"], payload["scenes"][1]["claims_ref"])
        self.assertEqual(["claim_2"], payload["scenes"][2]["claims_ref"])

    def test_v2_llm_scene_planner_accepts_guarded_micro_scenes_from_same_section(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        script_draft = script_draft_fixture()
        script_draft["sections"][0]["narration"] = (
            "Speech AI có bản cập nhật mới. "
            "Bản cập nhật cải thiện độ tự nhiên của giọng nói. "
            "Nó cũng giảm độ trễ phản hồi trong hội thoại."
        )
        llm_response = {
            "scenes": [
                {
                    "section_id": "hook",
                    "subtitle_text": script_draft["hook"],
                    "on_screen_text": ["Bản tin AI giọng nói"],
                },
                {
                    "section_id": "section_1",
                    "subtitle_text": "Speech AI có bản cập nhật mới.",
                    "on_screen_text": ["Cập nhật Speech AI"],
                    "claims_ref": ["claim_1"],
                },
                {
                    "section_id": "section_1",
                    "subtitle_text": "Bản cập nhật cải thiện độ tự nhiên của giọng nói.",
                    "on_screen_text": ["Giọng nói tự nhiên hơn"],
                    "claims_ref": ["claim_1"],
                },
                {
                    "section_id": "section_1",
                    "subtitle_text": "Nó cũng giảm độ trễ phản hồi trong hội thoại.",
                    "on_screen_text": ["Phản hồi nhanh hơn"],
                    "claims_ref": ["claim_1"],
                },
                {
                    "section_id": "section_2",
                    "subtitle_text": script_draft["sections"][1]["narration"],
                    "on_screen_text": ["Conversational AI"],
                    "claims_ref": ["claim_2"],
                },
                {
                    "section_id": "outro",
                    "subtitle_text": script_draft["closing"],
                    "on_screen_text": ["Tóm tắt nhanh"],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            script_path.write_text(json.dumps(script_draft), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_scene_plan(payload)
        self.assertEqual(6, len(payload["scenes"]))
        self.assertEqual(
            [
                "Speech AI có bản cập nhật mới.",
                "Bản cập nhật cải thiện độ tự nhiên của giọng nói.",
                "Nó cũng giảm độ trễ phản hồi trong hội thoại.",
            ],
            [scene["subtitle_text"] for scene in payload["scenes"][1:4]],
        )
        for scene in payload["scenes"]:
            duration = scene["end_sec"] - scene["start_sec"]
            self.assertGreaterEqual(duration, 4)
            self.assertLessEqual(duration, 7)
        self.assertEqual(["claim_1"], payload["scenes"][1]["claims_ref"])
        self.assertEqual(["claim_1"], payload["scenes"][2]["claims_ref"])
        self.assertEqual(["claim_1"], payload["scenes"][3]["claims_ref"])
        self.assertEqual("Nguồn: example-source", payload["scenes"][1]["source_card"]["label"])

    def test_v2_llm_scene_planner_splits_long_section_when_llm_returns_one_scene(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        script_draft = script_draft_fixture()
        script_draft["sections"] = [
            {
                "section_id": "section_1",
                "story_id": "story_1",
                "headline": "Speech AI có bản cập nhật mới",
                "narration": (
                    "Speech AI có bản cập nhật mới. "
                    "Bản cập nhật cải thiện độ tự nhiên của giọng nói. "
                    "Nó cũng giảm độ trễ phản hồi trong hội thoại."
                ),
                "claims_ref": ["claim_1"],
                "citations": [
                    {
                        "url": "https://example.com/speech-ai-news",
                        "source_id": "example-source",
                        "title": "Speech AI update",
                    }
                ],
            }
        ]
        llm_response = {
            "scenes": [
                {
                    "section_id": "hook",
                    "subtitle_text": script_draft["hook"],
                    "on_screen_text": ["Bản tin AI giọng nói"],
                },
                {
                    "section_id": "section_1",
                    "subtitle_text": script_draft["sections"][0]["narration"],
                    "on_screen_text": ["Speech AI"],
                    "claims_ref": ["claim_1"],
                },
                {
                    "section_id": "outro",
                    "subtitle_text": script_draft["closing"],
                    "on_screen_text": ["Tóm tắt nhanh"],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            script_path.write_text(json.dumps(script_draft), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_scene_plan(payload)
        self.assertEqual(5, len(payload["scenes"]))
        self.assertEqual(
            [
                "Speech AI có bản cập nhật mới.",
                "Bản cập nhật cải thiện độ tự nhiên của giọng nói.",
                "Nó cũng giảm độ trễ phản hồi trong hội thoại.",
            ],
            [scene["subtitle_text"] for scene in payload["scenes"][1:4]],
        )
        self.assertTrue(all(scene["section_id"] == "section_1" for scene in payload["scenes"][1:4]))
        self.assertTrue(all(scene["claims_ref"] == ["claim_1"] for scene in payload["scenes"][1:4]))

    def test_v2_llm_scene_planner_rejects_scene_text_over_budget(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        script_draft = script_draft_fixture()
        script_draft["hook"] = " ".join(["Hook"] * 40)
        llm_response = {
            "scenes": [
                {
                    "section_id": "hook",
                    "subtitle_text": " ".join(["Hook"] * 40),
                    "on_screen_text": [" ".join(["Onscreen"] * 20)],
                }
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            script_path.write_text(json.dumps(script_draft), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("subtitle_text exceeds 120 characters", result.stderr)

    def test_v3_llm_scene_planner_repairs_long_on_screen_text_before_validation(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        llm_response = {
            "scenes": [
                {
                    "section_id": "hook",
                    "subtitle_text": "Ba tin Speech AI dang chu y.",
                    "on_screen_text": [
                        "Ban tin Speech AI va voice agent co nhieu diem moi dang chu y trong hom nay",
                    ],
                },
                {
                    "section_id": "section_1",
                    "subtitle_text": "Tin thu 1: Speech AI co ban cap nhat moi.",
                    "on_screen_text": [
                        "Speech AI dang co ban cap nhat moi voi nhieu cai tien ve giong noi tu nhien",
                        "Do tre phan hoi cung duoc cai thien trong cac ung dung hoi thoai bang giong noi",
                    ],
                    "claims_ref": ["claim_1"],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_scene_plan(payload)
        for scene in payload["scenes"]:
            self.assertTrue(all(len(item) <= 60 for item in scene["on_screen_text"]))
            self.assertLessEqual(sum(len(item) for item in scene["on_screen_text"]), 120)

    def test_v2_llm_scene_planner_writes_preview_debug_report(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        llm_response = {
            "scenes": [
                {
                    "section_id": "hook",
                    "subtitle_text": "Ba tin Speech AI dang chu y.",
                    "on_screen_text": ["Ban tin AI giong noi"],
                },
                {
                    "section_id": "section_1",
                    "subtitle_text": "Tin thu 1: Speech AI co ban cap nhat moi.",
                    "on_screen_text": ["Speech AI"],
                    "claims_ref": ["claim_1"],
                },
                {
                    "section_id": "outro",
                    "subtitle_text": "Theo doi de cap nhat tin AI moi moi ngay.",
                    "on_screen_text": ["Tom tat nhanh"],
                },
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            preview_path = Path(temp_dir) / "preview.md"
            script_path.write_text(json.dumps(script_draft_fixture()), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--preview-output",
                    str(preview_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            preview = preview_path.read_text(encoding="utf-8")

        self.assertIn("# ScenePlan Preview", preview)
        self.assertIn("Source Card Coverage", preview)
        self.assertIn("factual scenes: 2", preview)
        self.assertIn("with source card: 2", preview)
        self.assertIn("scene_2", preview)
        self.assertIn("subtitle length", preview)

    def test_v4_llm_scene_planner_outputs_scene_plan_with_target_warnings(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        generator_script = PROJECT_ROOT / "scripts" / "generate-scene-plan-llm.mjs"
        script_draft = script_draft_fixture()
        script_draft["target_duration_sec"] = 105
        llm_response = {
            "scenes": [
                {
                    "section_id": "hook",
                    "subtitle_text": script_draft["hook"],
                    "on_screen_text": ["Ban tin AI giong noi"],
                },
                {
                    "section_id": "section_1",
                    "subtitle_text": script_draft["sections"][0]["narration"],
                    "on_screen_text": ["Speech AI"],
                    "claims_ref": ["claim_1"],
                },
                {
                    "section_id": "section_2",
                    "subtitle_text": script_draft["sections"][1]["narration"],
                    "on_screen_text": ["Conversational AI"],
                    "claims_ref": ["claim_2"],
                },
                {
                    "section_id": "outro",
                    "subtitle_text": script_draft["closing"],
                    "on_screen_text": ["Tom tat nhanh"],
                },
            ]
        }

        self.assertEqual(
            "node scripts/generate-scene-plan-llm.mjs --preview-output data/scene-plans/preview.md",
            package_json["scripts"]["mvp:v4:generate-scene-plan"],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script-draft.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "scene-plan.json"
            preview_path = Path(temp_dir) / "preview.md"
            script_path.write_text(json.dumps(script_draft), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(script_path),
                    "--output",
                    str(output_path),
                    "--preview-output",
                    str(preview_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            preview = preview_path.read_text(encoding="utf-8")

        self.assert_valid_scene_plan(payload)
        self.assertEqual("scene_plan_mvp_v4_latest", payload["scene_plan_id"])
        self.assertLess(len(payload["scenes"]), 15)
        self.assertIn("## MVP v4 Warnings", preview)
        self.assertIn("scene count below target", preview)
        self.assertIn("duration below target", preview)
        self.assertIn("layout run", preview)


if __name__ == "__main__":
    unittest.main()
