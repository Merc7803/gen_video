from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence
from pathlib import Path


DEFAULT_VOICE = "vi-VN-HoaiMyNeural"


async def synthesize_speech(
    text: str,
    output_path: str | Path,
    *,
    voice: str = DEFAULT_VOICE,
    srt_output_path: str | Path | None = None,
) -> Path:
    cleaned_text = text.strip()
    if not cleaned_text:
        raise ValueError("text must not be empty")

    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    import edge_tts

    communicate = edge_tts.Communicate(cleaned_text, voice)
    if srt_output_path is None:
        await communicate.save(str(destination))
        return destination

    subtitles_destination = Path(srt_output_path)
    subtitles_destination.parent.mkdir(parents=True, exist_ok=True)

    sub_maker = edge_tts.SubMaker()
    with destination.open("wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                sub_maker.feed(chunk)

    subtitles_destination.write_text(
        sub_maker.get_srt(),
        encoding="utf-8",
    )
    return destination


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
            srt_output_path=args.srt_output,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
