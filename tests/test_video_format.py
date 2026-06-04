from __future__ import annotations

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from pipelines.video_format import DEFAULT_VIDEO_FORMAT


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "scene-plan.schema.json"


def load_scene_plan_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


class DefaultVideoFormatTests(unittest.TestCase):
    def test_default_video_format_is_9_16_shorts_format(self) -> None:
        self.assertEqual(
            {
                "aspect_ratio": "9:16",
                "width": 1080,
                "height": 1920,
                "fps": 30,
            },
            DEFAULT_VIDEO_FORMAT,
        )

    def test_default_video_format_matches_scene_plan_schema(self) -> None:
        schema = load_scene_plan_schema()
        validator = Draft202012Validator(
            schema["$defs"]["video_format"],
            format_checker=FormatChecker(),
        )

        errors = list(validator.iter_errors(DEFAULT_VIDEO_FORMAT))

        self.assertEqual([], errors)


if __name__ == "__main__":
    unittest.main()
