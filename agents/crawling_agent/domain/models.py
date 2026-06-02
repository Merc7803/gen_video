from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal


SourceType = Literal["rss", "gdelt"]
RunStatus = Literal["running", "success", "partial_success", "failed"]
StepStatus = Literal["success", "failed"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    type: SourceType
    enabled: bool = True
    url: str | None = None
    query: str | None = None
    tags: list[str] = field(default_factory=list)
    language: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ArticleCandidate:
    title: str
    url: str
    source_id: str
    canonical_url: str
    content_hash: str
    published_at: datetime | None = None
    discovered_at: datetime = field(default_factory=utc_now)
    summary: str | None = None
    content_text: str | None = None
    language: str | None = None
    tags: list[str] = field(default_factory=list)
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CrawlRun:
    id: str
    started_at: datetime
    finished_at: datetime | None
    status: RunStatus
    total_sources: int = 0
    total_candidates: int = 0
    inserted_count: int = 0
    duplicate_count: int = 0
    error_count: int = 0


@dataclass(frozen=True)
class CrawlStep:
    run_id: str
    source_id: str | None
    step: str
    status: StepStatus
    input_count: int = 0
    output_count: int = 0
    duration_ms: int = 0
    message: str | None = None
    error: str | None = None
