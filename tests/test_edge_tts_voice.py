from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from pipelines.voice.edge_tts import (
    DEFAULT_RATE,
    DEFAULT_VOICE,
    FALLBACK_VOICES,
    main,
    synthesize_speech,
)


class FakeCommunicate:
    calls: list[tuple[str, str, str]] = []
    saves: list[Path] = []

    def __init__(self, text: str, voice: str, *, rate: str = "+0%") -> None:
        self.calls.append((text, voice, rate))

    async def save(self, output_path: str) -> None:
        self.saves.append(Path(output_path))

    async def stream(self):
        yield {"type": "audio", "data": b"audio-bytes"}
        yield {
            "type": "SentenceBoundary",
            "offset": 0,
            "duration": 10000000,
            "text": "Xin chao",
        }


class FakeSubMaker:
    fed_chunks: list[dict] = []

    def feed(self, chunk: dict) -> None:
        self.fed_chunks.append(chunk)

    def get_srt(self) -> str:
        return "1\n00:00:00,000 --> 00:00:01,000\nXin chao\n"


class NoAudioReceived(Exception):
    pass


class FailingThenWorkingCommunicate(FakeCommunicate):
    async def stream(self):
        if self.calls[-1][1] == DEFAULT_VOICE:
            raise NoAudioReceived("No audio was received")

        yield {"type": "audio", "data": b"fallback-audio"}
        yield {
            "type": "SentenceBoundary",
            "offset": 0,
            "duration": 10000000,
            "text": "Xin chao",
        }


class EdgeTtsVoiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        FakeCommunicate.calls = []
        FakeCommunicate.saves = []
        FakeSubMaker.fed_chunks = []
        self.edge_tts_module = SimpleNamespace(
            Communicate=FakeCommunicate,
            SubMaker=FakeSubMaker,
        )

    async def test_synthesize_speech_saves_audio_with_default_voice(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "nested" / "voice.mp3"

            with patch.dict(sys.modules, {"edge_tts": self.edge_tts_module}):
                result = await synthesize_speech("Xin chao MVP", output_path)

            self.assertEqual(output_path, result)
            self.assertEqual([("Xin chao MVP", DEFAULT_VOICE, DEFAULT_RATE)], FakeCommunicate.calls)
            self.assertEqual([output_path], FakeCommunicate.saves)
            self.assertTrue(output_path.parent.exists())

    async def test_synthesize_speech_passes_configured_rate_to_edge_tts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "voice.mp3"

            with patch.dict(sys.modules, {"edge_tts": self.edge_tts_module}):
                result = await synthesize_speech("Xin chao MVP", output_path, rate="-5%")

            self.assertEqual(output_path, result)
            self.assertEqual([("Xin chao MVP", DEFAULT_VOICE, "-5%")], FakeCommunicate.calls)

    async def test_synthesize_speech_writes_audio_and_srt_when_srt_output_is_set(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            audio_path = Path(temp_dir) / "audio" / "voice.mp3"
            srt_path = Path(temp_dir) / "subtitles" / "voice.srt"

            with patch.dict(sys.modules, {"edge_tts": self.edge_tts_module}):
                result = await synthesize_speech(
                    "Xin chao MVP",
                    audio_path,
                    srt_output_path=srt_path,
                )

            self.assertEqual(audio_path, result)
            self.assertEqual(b"audio-bytes", audio_path.read_bytes())
            self.assertEqual(
                "1\n00:00:00,000 --> 00:00:01,000\nXin chao\n",
                srt_path.read_text(encoding="utf-8"),
            )
            self.assertEqual(
                [
                    {
                        "type": "SentenceBoundary",
                        "offset": 0,
                        "duration": 10000000,
                        "text": "Xin chao",
                    },
                ],
                FakeSubMaker.fed_chunks,
            )

    async def test_synthesize_speech_falls_back_when_default_voice_returns_no_audio(
        self,
    ) -> None:
        edge_tts_module = SimpleNamespace(
            Communicate=FailingThenWorkingCommunicate,
            SubMaker=FakeSubMaker,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            audio_path = Path(temp_dir) / "audio" / "voice.mp3"
            srt_path = Path(temp_dir) / "subtitles" / "voice.srt"

            with patch.dict(sys.modules, {"edge_tts": edge_tts_module}):
                result = await synthesize_speech(
                    "Xin chao MVP",
                    audio_path,
                    srt_output_path=srt_path,
                )

            self.assertEqual(audio_path, result)
            self.assertEqual(b"fallback-audio", audio_path.read_bytes())
        self.assertEqual(
            [
                ("Xin chao MVP", DEFAULT_VOICE, DEFAULT_RATE),
                ("Xin chao MVP", FALLBACK_VOICES[0], DEFAULT_RATE),
            ],
            FakeCommunicate.calls,
        )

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
            rate=DEFAULT_RATE,
            srt_output_path=None,
        )

    def test_cli_accepts_srt_output_argument(self) -> None:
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
                    "--srt-output",
                    "data/voice-renders/demo.srt",
                ]
            )

        self.assertEqual(0, exit_code)
        synthesize.assert_awaited_once_with(
            "Xin chao",
            Path("data/voice-renders/demo.mp3"),
            voice=DEFAULT_VOICE,
            rate=DEFAULT_RATE,
            srt_output_path=Path("data/voice-renders/demo.srt"),
        )

    def test_cli_accepts_rate_argument(self) -> None:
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
                    "--rate",
                    "-5%",
                ]
            )

        self.assertEqual(0, exit_code)
        synthesize.assert_awaited_once_with(
            "Xin chao",
            Path("data/voice-renders/demo.mp3"),
            voice=DEFAULT_VOICE,
            rate="-5%",
            srt_output_path=None,
        )

    def test_cli_accepts_text_file_argument(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            text_path = Path(temp_dir) / "latest.txt"
            text_path.write_text("Bản tin AI thật.", encoding="utf-8")

            with patch(
                "pipelines.voice.edge_tts.synthesize_speech",
                new=AsyncMock(),
            ) as synthesize:
                exit_code = main(
                    [
                        "--text-file",
                        str(text_path),
                        "--output",
                        "data/voice-renders/latest.mp3",
                        "--srt-output",
                        "data/voice-renders/latest.srt",
                    ]
                )

        self.assertEqual(0, exit_code)
        synthesize.assert_awaited_once_with(
            "Bản tin AI thật.",
            Path("data/voice-renders/latest.mp3"),
            voice=DEFAULT_VOICE,
            rate=DEFAULT_RATE,
            srt_output_path=Path("data/voice-renders/latest.srt"),
        )


if __name__ == "__main__":
    unittest.main()
