from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from collections.abc import Sequence


DEFAULT_VOICE = "vi-VN-HoaiMyNeural"


async def synthesize_speech(
    text: str,
    output_path: str | Path,
    *,
    voice: str = DEFAULT_VOICE,
) -> Path:
    cleaned_text = text.strip()
    if not cleaned_text:
        raise ValueError("text must not be empty")

    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    import edge_tts

    communicate = edge_tts.Communicate(cleaned_text, voice)
    await communicate.save(str(destination))
    return destination


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate MVP voice audio with edge-tts.",
    )
    parser.add_argument("--text", required=True, help="Narration text to synthesize.")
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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    asyncio.run(
        synthesize_speech(
            args.text,
            args.output,
            voice=args.voice,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
