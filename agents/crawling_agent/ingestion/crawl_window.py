from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from crawling_agent.domain import ArticleCandidate, Source, utc_now
from crawling_agent.storage import Repository


INITIAL_CRAWL_WINDOW_DAYS = 20


@dataclass(frozen=True)
class CrawlWindowResult:
    candidates: list[ArticleCandidate]
    skipped_initial_window: int = 0
    skipped_before_cursor: int = 0
    skipped_missing_timestamp: int = 0


def apply_crawl_window(
    repository: Repository,
    source: Source,
    candidates: list[ArticleCandidate],
    *,
    now: datetime | None = None,
    initial_window_days: int = INITIAL_CRAWL_WINDOW_DAYS,
    use_cursor: bool = True,
) -> CrawlWindowResult:
    now = _aware(now or utc_now())
    cursor = repository.get_source_cursor(source.id) if use_cursor else None
    cursor_timestamp = _parse_cursor_timestamp(cursor)
    cutoff = now - timedelta(days=initial_window_days)
    accepted: list[ArticleCandidate] = []
    skipped_initial_window = 0
    skipped_before_cursor = 0
    skipped_missing_timestamp = 0

    for candidate in candidates:
        effective_timestamp = _effective_timestamp(candidate)
        if effective_timestamp is None:
            skipped_missing_timestamp += 1
            continue

        if cursor_timestamp is None:
            if effective_timestamp < cutoff:
                skipped_initial_window += 1
                continue
        elif effective_timestamp <= cursor_timestamp:
            skipped_before_cursor += 1
            continue

        accepted.append(candidate)

    return CrawlWindowResult(
        candidates=accepted,
        skipped_initial_window=skipped_initial_window,
        skipped_before_cursor=skipped_before_cursor,
        skipped_missing_timestamp=skipped_missing_timestamp,
    )


def commit_crawl_window_cursor(
    repository: Repository,
    source: Source,
    result: CrawlWindowResult,
    *,
    now: datetime | None = None,
) -> None:
    repository.update_source_cursor(
        source.id,
        last_successful_scan_at=_aware(now or utc_now()),
        last_seen_published_at=_newest_effective_timestamp(result.candidates),
    )


def _effective_timestamp(candidate: ArticleCandidate) -> datetime | None:
    value = candidate.published_at or candidate.discovered_at
    return _aware(value) if value else None


def _newest_effective_timestamp(candidates: list[ArticleCandidate]) -> datetime | None:
    timestamps = [_effective_timestamp(candidate) for candidate in candidates]
    return max((timestamp for timestamp in timestamps if timestamp is not None), default=None)


def _parse_cursor_timestamp(cursor: dict | None) -> datetime | None:
    if not cursor:
        return None
    value = cursor.get("last_seen_published_at")
    if not value:
        return None
    return _aware(datetime.fromisoformat(str(value)))


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
