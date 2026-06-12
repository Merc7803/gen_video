from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "visual-plan.schema.json"


def scene_plan_fixture() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "scene_plan_id": "scene_plan_mvp_v4_latest",
        "script_id": "script_mvp_v4_latest",
        "video_format": {
            "aspect_ratio": "9:16",
            "width": 1080,
            "height": 1920,
            "fps": 30,
        },
        "scenes": [
            {
                "scene_id": "scene_1",
                "section_id": "hook",
                "start_sec": 0,
                "end_sec": 5,
                "visual_type": "hook_card",
                "on_screen_text": ["AI voice news"],
                "subtitle_text": "Tin mới về AI giọng nói.",
                "subtitle_mode": "burned_in",
                "asset_refs": [],
                "claims_ref": [],
                "source_card": None,
            },
            {
                "scene_id": "scene_2",
                "section_id": "section_1",
                "start_sec": 5,
                "end_sec": 10,
                "visual_type": "article_source_card",
                "on_screen_text": ["Deepgram voice agent"],
                "subtitle_text": "Deepgram công bố nền tảng voice agent mới.",
                "subtitle_mode": "burned_in",
                "asset_refs": [],
                "claims_ref": ["claim_1"],
                "source_card": {
                    "label": "Nguồn: deepgram-blog",
                    "url": "https://example.com/deepgram-voice-agent",
                    "source_id": "deepgram-blog",
                    "title": "Deepgram voice agent",
                },
            },
            {
                "scene_id": "scene_3",
                "section_id": "section_2",
                "start_sec": 10,
                "end_sec": 15,
                "visual_type": "article_source_card",
                "on_screen_text": ["Low latency speech"],
                "subtitle_text": "Bài viết nhấn mạnh độ trễ thấp cho hội thoại bằng giọng nói.",
                "subtitle_mode": "burned_in",
                "asset_refs": [],
                "claims_ref": ["claim_2"],
                "source_card": {
                    "label": "Nguồn: deepgram-blog",
                    "url": "https://example.com/deepgram-voice-agent",
                    "source_id": "deepgram-blog",
                    "title": "Deepgram voice agent",
                },
            },
        ],
    }


class VisualPlanGeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema)

    def assert_valid_visual_plan(self, payload: dict[str, Any]) -> None:
        self.assertEqual([], list(self.validator.iter_errors(payload)))

    def test_llm_visual_planner_normalizes_scene_visuals_and_warnings(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        generator_script = PROJECT_ROOT / "scripts" / "generate-visual-plan-llm.mjs"
        llm_response = {
            "visual_plan": {
                "scenes": [
                    {
                        "scene_id": "scene_1",
                        "visual_intent": "Mở đầu bằng headline động về AI giọng nói.",
                        "asset_type": "typography",
                        "search_query": "AI voice news motion typography",
                    },
                    {
                        "scene_id": "scene_2",
                        "visual_intent": "Dùng screenshot hoặc hình chính thức để minh họa Deepgram.",
                        "asset_type": "product_screenshot",
                        "search_query": "Deepgram voice agent product screenshot",
                    },
                    {
                        "scene_id": "scene_3",
                        "visual_intent": "Minh họa độ trễ thấp bằng motion graphic hội thoại.",
                        "asset_type": "motion_graphic",
                        "search_query": "low latency voice conversation animation",
                    },
                ]
            }
        }

        self.assertEqual(
            "node scripts/generate-visual-plan-llm.mjs",
            package_json["scripts"]["mvp:v4:generate-visual-plan"],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "scene-plan.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "visual-plan.json"
            llm_run_root = Path(temp_dir) / "llm-runs"
            input_path.write_text(json.dumps(scene_plan_fixture()), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(input_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                    "--llm-run-root",
                    str(llm_run_root),
                    "--llm-run-id",
                    "run-visual",
                    "--llm-item-id",
                    "scene-plan",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            artifact = json.loads(
                (llm_run_root / "run-visual" / "visual_planner" / "scene-plan.json").read_text(
                    encoding="utf-8",
                )
            )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assert_valid_visual_plan(payload)
        self.assertEqual("visual_plan_mvp_v4_latest", payload["visual_plan_id"])
        self.assertEqual("scene_plan_mvp_v4_latest", payload["scene_plan_id"])
        self.assertEqual(["scene_1", "scene_2", "scene_3"], [scene["scene_id"] for scene in payload["scenes"]])
        self.assertEqual("product_screenshot", payload["scenes"][1]["asset_type"])
        self.assertTrue(payload["scenes"][1]["source_requirements"]["requires_source_confirmation"])
        self.assertEqual("unknown_until_asset_collector", payload["scenes"][1]["license_metadata"]["license_status"])
        self.assertEqual("visual_planner", artifact["agent"])
        self.assertEqual(llm_response, artifact["raw_response"])
        self.assertEqual(payload, artifact["normalized_output"])
        self.assertEqual({"ok": True, "errors": []}, artifact["validation"])

    def test_llm_visual_planner_rejects_unknown_scene_id(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-visual-plan-llm.mjs"
        llm_response = {
            "scenes": [
                {
                    "scene_id": "scene_from_nowhere",
                    "visual_intent": "Không được nhận scene ngoài input.",
                    "asset_type": "typography",
                }
            ]
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "scene-plan.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "visual-plan.json"
            input_path.write_text(json.dumps(scene_plan_fixture()), encoding="utf-8")
            response_path.write_text(json.dumps(llm_response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(input_path),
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
        self.assertIn("scene_from_nowhere", result.stderr)
        self.assertIn("not present in ScenePlan input", result.stderr)

    def test_llm_visual_planner_loads_openai_key_from_dotenv(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-visual-plan-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            input_path = temp_path / "scene-plan.json"
            output_path = temp_path / "visual-plan.json"
            stub_path = temp_path / "fetch-stub.mjs"
            input_path.write_text(json.dumps(scene_plan_fixture()), encoding="utf-8")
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
            scene_id: "scene_1",
            visual_intent: "Mo dau bang typography ve AI voice.",
            asset_type: "typography",
          },
          {
            scene_id: "scene_2",
            visual_intent: "Minh hoa nen tang voice agent bang motion graphic.",
            asset_type: "motion_graphic",
          },
          {
            scene_id: "scene_3",
            visual_intent: "Minh hoa do tre thap bang bieu do don gian.",
            asset_type: "chart",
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
                    str(input_path),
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

        self.assert_valid_visual_plan(payload)
        self.assertEqual("visual_plan_mvp_v4_latest", payload["visual_plan_id"])


if __name__ == "__main__":
    unittest.main()
