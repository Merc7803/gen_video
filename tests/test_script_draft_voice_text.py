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

    def test_write_script_draft_narration_applies_pronunciation_dictionary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            script_path = temp_path / "script.json"
            dictionary_path = temp_path / "pronunciation.json"
            output_path = temp_path / "latest.txt"
            script_path.write_text(
                json.dumps(
                    {
                        "hook": "OpenAI ra mat GPT-4o.",
                        "sections": [{"narration": "Deepgram co cap nhat Speech AI."}],
                        "closing": "",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            dictionary_path.write_text(
                json.dumps(
                    [
                        {"term": "OpenAI", "spoken_as": "Open A I"},
                        {"term": "GPT-4o", "spoken_as": "G P T bon o"},
                        {"term": "Deepgram", "spoken_as": "Deep gram"},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            write_script_draft_narration(
                script_path,
                output_path,
                pronunciation_dictionary_path=dictionary_path,
            )

            self.assertEqual(
                "Open A I ra mat G P T bon o.\n\n"
                "Deep gram co cap nhat Speech AI.",
                output_path.read_text(encoding="utf-8"),
            )

    def test_build_script_draft_narration_rejects_empty_result(self) -> None:
        with self.assertRaises(ValueError):
            build_script_draft_narration({"hook": "", "sections": [], "closing": ""})


if __name__ == "__main__":
    unittest.main()
