from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


DEFAULT_SCRIPT_DRAFT_PATH = Path("data/script-drafts/latest.json")
DEFAULT_OUTPUT_PATH = Path("data/voice-renders/latest.txt")


def _clean_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()


def build_script_draft_narration(script_draft: Mapping[str, Any]) -> str:
    parts: list[str] = []

    hook = _clean_text(script_draft.get("hook"))
    if hook:
        parts.append(hook)

    sections = script_draft.get("sections")
    if isinstance(sections, list):
        for section in sections:
            if not isinstance(section, dict):
                continue
            narration = _clean_text(section.get("narration"))
            if narration:
                parts.append(narration)

    closing = _clean_text(script_draft.get("closing"))
    if closing:
        parts.append(closing)

    narration_text = "\n\n".join(parts)
    if not narration_text:
        raise ValueError("script draft narration must not be empty")
    return narration_text


def write_script_draft_narration(
    script_draft_path: str | Path = DEFAULT_SCRIPT_DRAFT_PATH,
    output_path: str | Path = DEFAULT_OUTPUT_PATH,
) -> Path:
    source = Path(script_draft_path)
    destination = Path(output_path)
    script_draft = json.loads(source.read_text(encoding="utf-8-sig"))
    narration_text = build_script_draft_narration(script_draft)

    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(narration_text, encoding="utf-8")
    return destination


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate narration text from the latest MVP ScriptDraft.",
    )
    parser.add_argument(
        "--script-draft",
        type=Path,
        default=DEFAULT_SCRIPT_DRAFT_PATH,
        help=f"ScriptDraft JSON input path. Defaults to {DEFAULT_SCRIPT_DRAFT_PATH}.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Narration text output path. Defaults to {DEFAULT_OUTPUT_PATH}.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    write_script_draft_narration(args.script_draft, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
