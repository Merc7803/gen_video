from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from crawling_agent.domain import Source
from crawling_agent.ingestion.url_safety import UnsafeUrlError, validate_fetch_url


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SOURCE_CONFIG_SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "source-config.schema.json"
_SOURCE_CONFIG_VALIDATOR: Draft202012Validator | None = None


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
    if item.get("schema_version") == "1":
        return _source_from_source_config_v1(item)

    source_type = item["type"]
    if source_type == "rss":
        raise ValueError("RSS sources must use SourceConfig v1")
    if source_type not in {"rss", "gdelt"}:
        raise ValueError(f"Unsupported source type: {source_type}")
    mvp_enabled = bool(item.get("mvp_enabled", True))
    return Source(
        id=str(item["id"]),
        name=str(item.get("name") or item["id"]),
        type=source_type,
        enabled=bool(item.get("enabled", True)) and mvp_enabled,
        url=item.get("url"),
        query=item.get("query"),
        tags=list(item.get("tags") or []),
        language=item.get("language"),
        metadata={k: v for k, v in item.items() if k not in {"id", "name", "type", "enabled", "url", "query", "tags", "language"}},
    )


def _source_from_source_config_v1(item: dict[str, Any]) -> Source:
    _validate_source_config_v1(item)
    try:
        validate_fetch_url(str(item["url"]))
    except UnsafeUrlError as exc:
        raise ValueError(f"unsafe RSS URL for {item['source_id']}: {exc}") from exc

    status = str(item["status"])
    mvp_enabled = bool(item.get("mvp_enabled", True))
    metadata = {
        "schema_version": item["schema_version"],
        "tier": item["tier"],
        "evidence_policy": item["evidence_policy"],
        "status": status,
        "mvp_enabled": mvp_enabled,
    }
    for optional_key in ("priority", "noise_profile", "disabled_reason", "notes"):
        if optional_key in item:
            metadata[optional_key] = item[optional_key]

    return Source(
        id=str(item["source_id"]),
        name=str(item["name"]),
        type="rss",
        enabled=status == "active" and mvp_enabled,
        url=str(item["url"]),
        tags=list(item["topics"]),
        language=str(item["language"]),
        metadata=metadata,
    )


def _validate_source_config_v1(item: dict[str, Any]) -> None:
    validator = _source_config_validator()
    errors = sorted(validator.iter_errors(item), key=lambda error: list(error.path))
    if errors:
        first = errors[0]
        path = ".".join(str(part) for part in first.path) or "<root>"
        raise ValueError(f"invalid SourceConfig v1 at {path}: {first.message}")


def _source_config_validator() -> Draft202012Validator:
    global _SOURCE_CONFIG_VALIDATOR
    if _SOURCE_CONFIG_VALIDATOR is None:
        schema = json.loads(SOURCE_CONFIG_SCHEMA_PATH.read_text(encoding="utf-8"))
        _SOURCE_CONFIG_VALIDATOR = Draft202012Validator(
            schema,
            format_checker=FormatChecker(),
        )
    return _SOURCE_CONFIG_VALIDATOR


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
