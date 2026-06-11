from __future__ import annotations

import json
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "scene-plan.schema.json"


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def source_card() -> dict[str, str]:
    return {
        "label": "Source: Example Source",
        "url": "https://example.com/speech-ai-news",
        "source_id": "example-source",
        "title": "Speech AI update",
    }


def valid_scene_plan() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "scene_plan_id": "scene_plan_20260604_mvp",
        "script_id": "script_20260604_mvp",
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
                "subtitle_text": "Ba tin AI giong noi dang chu y hom nay.",
                "subtitle_mode": "burned_in",
                "asset_refs": [],
                "claims_ref": [],
                "source_card": None,
            },
            {
                "scene_id": "scene_2",
                "section_id": "section_1",
                "start_sec": 5,
                "end_sec": 25,
                "visual_type": "article_source_card",
                "on_screen_text": ["Speech AI update"],
                "subtitle_text": "Mot nguon chinh thuc vua cong bo cap nhat moi.",
                "subtitle_mode": "burned_in",
                "asset_refs": [],
                "claims_ref": ["claim_1"],
                "source_card": source_card(),
            },
            {
                "scene_id": "scene_3",
                "section_id": "outro",
                "start_sec": 25,
                "end_sec": 30,
                "visual_type": "outro_card",
                "on_screen_text": ["Follow for more"],
                "subtitle_text": "Theo doi de cap nhat tin AI moi ngay.",
                "subtitle_mode": "burned_in",
                "asset_refs": [],
                "claims_ref": [],
                "source_card": None,
            },
        ],
    }


class ScenePlanSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = load_schema()
        cls.validator = Draft202012Validator(
            cls.schema,
            format_checker=FormatChecker(),
        )

    def assert_valid(self, payload: dict[str, Any]) -> None:
        errors = list(self.validator.iter_errors(payload))
        self.assertEqual([], errors)

    def assert_invalid(self, payload: dict[str, Any]) -> None:
        errors = list(self.validator.iter_errors(payload))
        self.assertTrue(errors)

    def test_schema_uses_draft_2020_12_and_versioned_id(self) -> None:
        self.assertEqual(
            "https://json-schema.org/draft/2020-12/schema",
            self.schema["$schema"],
        )
        self.assertEqual(
            "urn:gen-video:schemas:v1:scene-plan",
            self.schema["$id"],
        )
        self.assertFalse(self.schema["additionalProperties"])

    def test_accepts_valid_mvp_scene_plan(self) -> None:
        self.assert_valid(valid_scene_plan())

    def test_accepts_mvp_v4_scene_plan_with_up_to_twenty_two_scenes(self) -> None:
        payload = valid_scene_plan()
        base_scene = deepcopy(payload["scenes"][1])
        payload["scenes"] = []

        for index in range(22):
            scene = deepcopy(base_scene)
            scene["scene_id"] = f"scene_{index + 1}"
            scene["start_sec"] = index * 5
            scene["end_sec"] = (index + 1) * 5
            payload["scenes"].append(scene)

        self.assert_valid(payload)

    def test_rejects_wrong_video_format(self) -> None:
        invalid_values = {
            "aspect_ratio": "16:9",
            "width": 720,
            "height": 1280,
            "fps": 60,
        }
        for field, value in invalid_values.items():
            with self.subTest(field=field):
                payload = valid_scene_plan()
                payload["video_format"][field] = value

                self.assert_invalid(payload)

    def test_rejects_scene_with_claims_but_null_source_card(self) -> None:
        payload = valid_scene_plan()
        payload["scenes"][1]["source_card"] = None

        self.assert_invalid(payload)

    def test_rejects_claim_scene_with_incomplete_source_card(self) -> None:
        payload = valid_scene_plan()
        del payload["scenes"][1]["source_card"]["url"]

        self.assert_invalid(payload)

    def test_rejects_claim_scene_with_non_https_source_card_url(self) -> None:
        payload = valid_scene_plan()
        payload["scenes"][1]["source_card"]["url"] = "http://example.com/story"

        self.assert_invalid(payload)

    def test_rejects_scene_without_source_card_property(self) -> None:
        payload = valid_scene_plan()
        del payload["scenes"][1]["source_card"]

        self.assert_invalid(payload)

    def test_allows_hook_or_outro_without_claims_to_have_null_source_card(self) -> None:
        payload = valid_scene_plan()

        self.assertEqual([], payload["scenes"][0]["claims_ref"])
        self.assertIsNone(payload["scenes"][0]["source_card"])
        self.assert_valid(payload)

    def test_rejects_unknown_visual_type_or_subtitle_mode(self) -> None:
        invalid_values = {
            "visual_type": "avatar_scene",
            "subtitle_mode": "external_srt",
        }
        for field, value in invalid_values.items():
            with self.subTest(field=field):
                payload = valid_scene_plan()
                payload["scenes"][1][field] = value

                self.assert_invalid(payload)

    def test_rejects_non_positive_end_time_or_negative_start_time(self) -> None:
        invalid_values = {
            "start_sec": -1,
            "end_sec": 0,
        }
        for field, value in invalid_values.items():
            with self.subTest(field=field):
                payload = valid_scene_plan()
                payload["scenes"][1][field] = value

                self.assert_invalid(payload)

    def test_rejects_unknown_property(self) -> None:
        payload = deepcopy(valid_scene_plan())
        payload["transition"] = "fade"

        self.assert_invalid(payload)


if __name__ == "__main__":
    unittest.main()
