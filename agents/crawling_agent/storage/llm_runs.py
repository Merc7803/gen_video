from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable


DEFAULT_LLM_RUN_STORE_PATH = Path("data/llm-runs")
DEFAULT_LLM_RUN_RETENTION_DAYS = 14
LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMRunRecord:
    run_id: str
    agent: str
    item_id: str
    model: str
    prompt_input: dict[str, Any]
    raw_response: dict[str, Any]
    validation: dict[str, Any]
    normalized_output: dict[str, Any] | None = None
    latency_ms: int | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    cost_estimate_usd: float | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "run_id": self.run_id,
            "agent": self.agent,
            "item_id": self.item_id,
            "created_at": self.created_at.astimezone(UTC).isoformat(),
            "model": self.model,
            "prompt_input": self.prompt_input,
            "raw_response": self.raw_response,
            "normalized_output": self.normalized_output,
            "validation": self.validation,
            "latency_ms": self.latency_ms,
            "usage": self.usage,
            "cost_estimate_usd": self.cost_estimate_usd,
        }


class LLMRunStore:
    def __init__(
        self,
        root_path: str | Path = DEFAULT_LLM_RUN_STORE_PATH,
        *,
        manifest_writer: Callable[[Path, LLMRunRecord], None] | None = None,
    ) -> None:
        self.root_path = Path(root_path)
        self.manifest_writer = manifest_writer

    def record(self, record: LLMRunRecord) -> Path:
        artifact_path = self._artifact_path(record.run_id, record.agent, record.item_id)
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(
            f"{json.dumps(record.to_json(), ensure_ascii=False, indent=2)}\n",
            encoding="utf-8",
        )
        if self.manifest_writer:
            try:
                self.manifest_writer(artifact_path, record)
            except Exception as exc:  # pragma: no cover - defensive audit path
                LOGGER.warning("Failed to write LLM run manifest: %s", exc)
        return artifact_path

    def latest(self) -> Path | None:
        artifacts = list(self.root_path.glob("*/*/*.json"))
        if not artifacts:
            return None
        return max(artifacts, key=self._created_at_or_mtime)

    def apply_retention(self, *, retention_days: int = DEFAULT_LLM_RUN_RETENTION_DAYS, now: datetime | None = None) -> list[Path]:
        now = now or datetime.now(UTC)
        cutoff = now.astimezone(UTC).timestamp() - max(0, retention_days) * 24 * 60 * 60
        removed: list[Path] = []
        for artifact_path in self.root_path.glob("*/*/*.json"):
            if self._created_at_or_mtime(artifact_path).timestamp() < cutoff:
                artifact_path.unlink()
                removed.append(artifact_path)
                self._remove_empty_parents(artifact_path.parent)
        return removed

    def _artifact_path(self, run_id: str, agent: str, item_id: str) -> Path:
        return self.root_path / _safe_segment(run_id) / _safe_segment(agent) / f"{_safe_segment(item_id)}.json"

    def _created_at_or_mtime(self, artifact_path: Path) -> datetime:
        try:
            artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
            created_at = artifact.get("created_at")
            if isinstance(created_at, str) and created_at:
                return datetime.fromisoformat(created_at.replace("Z", "+00:00")).astimezone(UTC)
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        return datetime.fromtimestamp(artifact_path.stat().st_mtime, tz=UTC)

    def _remove_empty_parents(self, start: Path) -> None:
        current = start
        while current != self.root_path and self.root_path in current.parents:
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent


def _safe_segment(value: str) -> str:
    segment = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(value).strip()).strip(".-")
    return segment or "unknown"
