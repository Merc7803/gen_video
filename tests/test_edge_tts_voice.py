from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pipelines.voice.edge_tts import (
    DEFAULT_VOICE,
    main,
    synthesize_speech,
)


class FakeCommunicate:
    calls: list[tuple[str, str]] = []
    saves: list[Path] = []

    def __init__(self, text: str, voice: str) -> None:
        self.calls.append((text, voice))

    async def save(self, output_path: str) -> None:
        self.saves.append(Path(output_path))


class EdgeTtsVoiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        FakeCommunicate.calls = []
        FakeCommunicate.saves = []
        self.edge_tts_module = SimpleNamespace(Communicate=FakeCommunicate)

    async def test_synthesize_speech_saves_audio_with_default_voice(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "nested" / "voice.mp3"

            with patch.dict(sys.modules, {"edge_tts": self.edge_tts_module}):
                result = await synthesize_speech("Xin chao MVP", output_path)

            self.assertEqual(output_path, result)
            self.assertEqual([("Xin chao MVP", DEFAULT_VOICE)], FakeCommunicate.calls)
            self.assertEqual([output_path], FakeCommunicate.saves)
            self.assertTrue(output_path.parent.exists())

    async def test_synthesize_speech_rejects_empty_text(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "voice.mp3"

            with self.assertRaises(ValueError):
                await synthesize_speech("   ", output_path)

    def test_cli_passes_arguments_to_synthesize_speech(self) -> None:
        with patch(
            "pipelines.voice.edge_tts.synthesize_speech",
            new=AsyncMock(),
        ) as synthesize:
            exit_code = main(
                [
                    "--text",
                    "Xin chao",
                    "--output",
                    "data/voice-renders/demo.mp3",
                    "--voice",
                    "vi-VN-NamMinhNeural",
                ]
            )

        self.assertEqual(0, exit_code)
        synthesize.assert_awaited_once_with(
            "Xin chao",
            Path("data/voice-renders/demo.mp3"),
            voice="vi-VN-NamMinhNeural",
        )


if __name__ == "__main__":
    unittest.main()
