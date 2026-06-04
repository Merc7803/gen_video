from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pipelines.voice.script_draft_text import (
    build_script_draft_narration,
    write_script_draft_narration,
)


class ScriptDraftVoiceTextTests(unittest.TestCase):
    def test_build_script_draft_narration_joins_hook_sections_and_closing(self) -> None:
        script_draft = {
            "hook": "Ba tin AI dang chu y.",
            "sections": [
                {"narration": "Tin thu 1: Speech AI co tin moi."},
                {"narration": "Tin thu 2: Conversational AI co cap nhat."},
            ],
            "closing": "Hen gap lai trong ban tin sau.",
        }

        narration = build_script_draft_narration(script_draft)

        self.assertEqual(
            "\n\n".join(
                [
                    "Ba tin AI dang chu y.",
                    "Tin thu 1: Speech AI co tin moi.",
                    "Tin thu 2: Conversational AI co cap nhat.",
                    "Hen gap lai trong ban tin sau.",
                ]
            ),
            narration,
        )

    def test_write_script_draft_narration_reads_json_and_writes_utf8_text(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script.json"
            output_path = Path(temp_dir) / "nested" / "latest.txt"
            script_path.write_text(
                json.dumps(
                    {
                        "hook": "Bản tin AI hôm nay.",
                        "sections": [
                            {
                                "narration": (
                                    "Tin thứ 1: AI giọng nói đang cải thiện "
                                    "độ tự nhiên."
                                )
                            }
                        ],
                        "closing": "Theo dõi để cập nhật thêm.",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            result = write_script_draft_narration(script_path, output_path)

            self.assertEqual(output_path, result)
            self.assertEqual(
                "Bản tin AI hôm nay.\n\n"
                "Tin thứ 1: AI giọng nói đang cải thiện độ tự nhiên.\n\n"
                "Theo dõi để cập nhật thêm.",
                output_path.read_text(encoding="utf-8"),
            )

    def test_build_script_draft_narration_rejects_empty_result(self) -> None:
        with self.assertRaises(ValueError):
            build_script_draft_narration({"hook": "", "sections": [], "closing": ""})


if __name__ == "__main__":
    unittest.main()
