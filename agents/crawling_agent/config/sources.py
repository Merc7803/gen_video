from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from crawling_agent.domain import Source


def load_sources(path: str | Path) -> list[Source]:
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Sources config not found: {config_path}")
    data = _load_config(config_path)
    items = data.get("sources", [])
    return [_source_from_mapping(item) for item in items]


def _load_config(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        return json.loads(text)
    try:
        import yaml

        loaded = yaml.safe_load(text) or {}
        if not isinstance(loaded, dict):
            raise ValueError("sources config root must be a mapping")
        return loaded
    except ModuleNotFoundError:
        return _load_simple_sources_yaml(text)


def _source_from_mapping(item: dict[str, Any]) -> Source:
    source_type = item["type"]
    if source_type not in {"rss", "gdelt"}:
        raise ValueError(f"Unsupported source type: {source_type}")
    return Source(
        id=str(item["id"]),
        name=str(item.get("name") or item["id"]),
        type=source_type,
        enabled=bool(item.get("enabled", True)),
        url=item.get("url"),
        query=item.get("query"),
        tags=list(item.get("tags") or []),
        language=item.get("language"),
        metadata={k: v for k, v in item.items() if k not in {"id", "name", "type", "enabled", "url", "query", "tags", "language"}},
    )


def _load_simple_sources_yaml(text: str) -> dict[str, Any]:
    # Minimal fallback for the example config shape. Runtime should install PyYAML.
    sources: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line == "sources:":
            continue
        if line.startswith("- "):
            current = {}
            sources.append(current)
            line = line[2:].strip()
        if current is None or ":" not in line:
            continue
        key, value = line.split(":", 1)
        current[key.strip()] = _parse_scalar(value.strip())
    return {"sources": sources}


def _parse_scalar(value: str) -> Any:
    if value.lower() in {"true", "false"}:
        return value.lower() == "true"
    if value.startswith("[") and value.endswith("]"):
        return [part.strip().strip('"').strip("'") for part in value[1:-1].split(",") if part.strip()]
    return value.strip('"').strip("'")
