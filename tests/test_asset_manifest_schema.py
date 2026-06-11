from __future__ import annotations

import json
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "asset-manifest.schema.json"


def valid_manifest() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "run_id": "asset-run-1",
        "visual_plan_id": "visual-plan-1",
        "provider": "fixture",
        "summary": {
            "total_scenes": 1,
            "generated": 1,
            "cached": 0,
            "fallback": 0,
            "failed": 0,
            "request_count": 1,
            "retry_count": 0,
            "estimated_cost_usd": 0,
            "budget_limit_usd": 1,
            "budget_safety_margin": 0.2,
            "estimated_spent_usd": 0,
            "fallback_due_to_budget": 0,
            "image_pricing_source": "model_table",
            "vision_pricing_source": "model_table",
            "warnings": [],
        },
        "assets": [
            {
                "asset_id": "asset-scene-1",
                "scene_id": "scene-1",
                "visual_intent": "Explain a voice AI concept.",
                "status": "generated",
                "generation_method": "ai_image",
                "provider": "fixture",
                "model": "fixture-model",
                "prompt": "Editorial technology illustration.",
                "sanitized_prompt": "Editorial technology illustration.",
                "prompt_hash": "a" * 64,
                "local_path": "data/assets/runs/asset-run-1/scene-1.png",
                "cache_path": "data/assets/cache/aaaaaaaa.png",
                "format": "png",
                "width": 1024,
                "height": 1536,
                "aspect_ratio": 1024 / 1536,
                "size_bytes": 100,
                "checksum_sha256": "b" * 64,
                "created_at": "2026-06-11T00:00:00.000Z",
                "retry_count": 0,
                "latency_ms": 100,
                "estimated_cost_usd": 0,
                "ai_generated": True,
                "validation": {"ok": True, "errors": []},
                "decode_validation": {
                    "ok": True,
                    "format": "png",
                    "width": 1024,
                    "height": 1536,
                    "errors": [],
                },
                "vision_review": {
                    "status": "approved",
                    "attempts": 1,
                    "flags": [],
                    "reason": "Safe editorial illustration.",
                },
                "budget_status": "charged",
                "attempt_history": [],
                "warnings": [],
            }
        ],
    }


class AssetManifestSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema)

    def assert_valid(self, payload: dict[str, Any]) -> None:
        self.assertEqual([], list(self.validator.iter_errors(payload)))

    def assert_invalid(self, payload: dict[str, Any]) -> None:
        self.assertTrue(list(self.validator.iter_errors(payload)))

    def test_accepts_valid_asset_manifest(self) -> None:
        self.assert_valid(valid_manifest())

    def test_rejects_asset_without_scene_link(self) -> None:
        payload = deepcopy(valid_manifest())
        del payload["assets"][0]["scene_id"]

        self.assert_invalid(payload)

    def test_rejects_ai_asset_without_validation_result(self) -> None:
        payload = deepcopy(valid_manifest())
        del payload["assets"][0]["validation"]

        self.assert_invalid(payload)

    def test_rejects_ai_asset_without_vision_review(self) -> None:
        payload = deepcopy(valid_manifest())
        del payload["assets"][0]["vision_review"]

        self.assert_invalid(payload)


if __name__ == "__main__":
    unittest.main()
