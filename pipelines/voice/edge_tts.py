from __future__ import annotations

import argparse
import asyncio
import os
from collections.abc import Sequence
from pathlib import Path


DEFAULT_VOICE = "vi-VN-HoaiMyNeural"
DEFAULT_RATE = "+0%"
FALLBACK_VOICES = ("vi-VN-NamMinhNeural",)


def _is_no_audio_received(error: Exception) -> bool:
    return error.__class__.__name__ == "NoAudioReceived"


async def _synthesize_once(
    edge_tts_module: object,
    text: str,
    output_path: Path,
    *,
    voice: str,
    rate: str,
    srt_output_path: Path | None,
) -> None:
    communicate = edge_tts_module.Communicate(text, voice, rate=rate)
    if srt_output_path is None:
        await communicate.save(str(output_path))
        return

    sub_maker = edge_tts_module.SubMaker()
    with output_path.open("wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                sub_maker.feed(chunk)

    srt_output_path.write_text(
        sub_maker.get_srt(),
        encoding="utf-8",
    )


async def synthesize_speech(
    text: str,
    output_path: str | Path,
    *,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    srt_output_path: str | Path | None = None,
) -> Path:
    cleaned_text = text.strip()
    if not cleaned_text:
        raise ValueError("text must not be empty")

    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    import edge_tts

    if srt_output_path is None:
        subtitles_destination = None
    else:
        subtitles_destination = Path(srt_output_path)
        subtitles_destination.parent.mkdir(parents=True, exist_ok=True)

    attempted_voices = [voice, *(fallback for fallback in FALLBACK_VOICES if fallback != voice)]
    last_error: Exception | None = None

    for attempted_voice in attempted_voices:
        try:
            await _synthesize_once(
                edge_tts,
                cleaned_text,
                destination,
                voice=attempted_voice,
                rate=rate,
                srt_output_path=subtitles_destination,
            )
            return destination
        except Exception as error:
            if not _is_no_audio_received(error):
                raise
            last_error = error

    if last_error is not None:
        raise last_error
    raise RuntimeError("speech synthesis failed without an error")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate MVP voice audio with edge-tts.",
    )
    text_source = parser.add_mutually_exclusive_group(required=True)
    text_source.add_argument("--text", help="Narration text to synthesize.")
    text_source.add_argument(
        "--text-file",
        type=Path,
        help="UTF-8 narration text file to synthesize.",
    )
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Output audio path, for example data/voice-renders/demo.mp3.",
    )
    parser.add_argument(
        "--voice",
        default=DEFAULT_VOICE,
        help=f"edge-tts voice name. Defaults to {DEFAULT_VOICE}.",
    )
    parser.add_argument(
        "--rate",
        default=os.environ.get("VOICE_RATE", DEFAULT_RATE),
        help=f"edge-tts speaking rate. Defaults to {DEFAULT_RATE.replace('%', '%%')}.",
    )
    parser.add_argument(
        "--srt-output",
        type=Path,
        default=None,
        help="Optional SRT subtitle output path.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    text = (
        args.text_file.read_text(encoding="utf-8-sig")
        if args.text_file is not None
        else args.text
    )
    asyncio.run(
        synthesize_speech(
            text,
            args.output,
            voice=args.voice,
            rate=args.rate,
            srt_output_path=args.srt_output,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
