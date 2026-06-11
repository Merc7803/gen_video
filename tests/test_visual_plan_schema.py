from __future__ import annotations

import json
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "visual-plan.schema.json"


def valid_visual_plan() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "visual_plan_id": "visual_plan_mvp_v4_latest",
        "scene_plan_id": "scene_plan_mvp_v4_latest",
        "scenes": [
            {
                "scene_id": "scene_1",
                "visual_intent": "Giải thích ý chính bằng typography rõ ràng.",
                "asset_type": "typography",
                "search_query": "Speech AI voice interface explainer",
                "source_requirements": {
                    "must_be_from_article": False,
                    "allowed_sources": ["generated_typography"],
                    "avoid_misleading_evidence": True,
                    "requires_source_confirmation": False,
                },
                "fallback_strategy": "Dùng motion graphic chữ nếu không có asset phù hợp.",
                "license_metadata": {
                    "license_status": "generated_no_external_asset",
                    "requires_attribution": False,
                    "notes": "No external asset required for typography.",
                },
                "warnings": [],
            }
        ],
        "warnings": [],
    }


class VisualPlanSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema)

    def assert_valid(self, payload: dict[str, Any]) -> None:
        self.assertEqual([], list(self.validator.iter_errors(payload)))

    def assert_invalid(self, payload: dict[str, Any]) -> None:
        self.assertTrue(list(self.validator.iter_errors(payload)))

    def test_accepts_valid_visual_plan(self) -> None:
        self.assert_valid(valid_visual_plan())

    def test_rejects_unknown_asset_type(self) -> None:
        payload = valid_visual_plan()
        payload["scenes"][0]["asset_type"] = "random_image"

        self.assert_invalid(payload)

    def test_rejects_missing_license_metadata(self) -> None:
        payload = deepcopy(valid_visual_plan())
        del payload["scenes"][0]["license_metadata"]

        self.assert_invalid(payload)


if __name__ == "__main__":
    unittest.main()
