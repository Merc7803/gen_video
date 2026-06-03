from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from typing import Any

import feedparser

from crawling_agent.domain import ArticleCandidate, Source, utc_now
from crawling_agent.extraction import canonicalize_url, content_hash, parse_datetime
from crawling_agent.ingestion.base import RawPayloadContext, SourceAdapter
from crawling_agent.ingestion.fetch import FetchPolicy, WebFetcher
from crawling_agent.ingestion.url_safety import Resolver, default_resolver


class RSSAdapter(SourceAdapter):
    def __init__(
        self,
        timeout_seconds: float = 20.0,
        user_agent: str = "CrawlingAgent/0.1",
        opener: Any | None = None,
        resolver: Resolver = default_resolver,
        max_redirects: int = 5,
        retries: int = 0,
        backoff_seconds: float = 0,
        max_response_bytes: int = 2_000_000,
        respect_robots: bool = True,
    ) -> None:
        self.fetcher = WebFetcher(
            policy=FetchPolicy(
                timeout_seconds=timeout_seconds,
                user_agent=user_agent,
                retries=retries,
                backoff_seconds=backoff_seconds,
                max_redirects=max_redirects,
                max_response_bytes=max_response_bytes,
                respect_robots=respect_robots,
            ),
            opener=opener,
            resolver=resolver,
        )

    def fetch(self, source: Source, context: RawPayloadContext | None = None) -> list[ArticleCandidate]:
        if not source.url:
            raise ValueError(f"RSS source {source.id} is missing url")
        raw_bytes = self._download(source.url)
        if context is not None:
            context.record(
                source_id=source.id,
                payload_type="feed",
                url=source.url,
                body=raw_bytes,
                content_type="application/rss+xml",
            )
        return parse_rss_bytes(raw_bytes, source)

    def _download(self, url: str) -> bytes:
        return self.fetcher.fetch(url).body


def parse_rss_bytes(raw_bytes: bytes, source: Source) -> list[ArticleCandidate]:
    parsed = feedparser.parse(raw_bytes)
    feed_bozo = bool(getattr(parsed, "bozo", False))
    bozo_exception = getattr(parsed, "bozo_exception", None)
    return [
        _candidate_from_feedparser_entry(entry, source, feed_bozo, bozo_exception)
        for entry in parsed.entries
        if _entry_value(entry, "link")
    ]


def _candidate_from_feedparser_entry(
    entry: Any,
    source: Source,
    feed_bozo: bool,
    bozo_exception: object | None,
) -> ArticleCandidate:
    title = html.unescape(str(_entry_value(entry, "title", "")).strip())
    url = str(_entry_value(entry, "link")).strip()
    published_at = parse_datetime(_entry_value(entry, "published") or _entry_value(entry, "updated"))
    canonical_url = canonicalize_url(url)
    raw_metadata = {
        "adapter": "rss",
        "id": _entry_value(entry, "id"),
        "feed_bozo": feed_bozo,
    }
    if bozo_exception is not None:
        raw_metadata["feed_bozo_exception"] = str(bozo_exception)
    return ArticleCandidate(
        title=title,
        url=url,
        source_id=source.id,
        canonical_url=canonical_url,
        content_hash=content_hash(title, published_at, source.id),
        published_at=published_at,
        discovered_at=utc_now(),
        summary=_entry_value(entry, "summary"),
        language=source.language,
        tags=source.tags,
        raw_metadata=raw_metadata,
    )


def _entry_value(entry: Any, name: str, default: Any = None) -> Any:
    if isinstance(entry, dict):
        return entry.get(name, default)
    return getattr(entry, name, default)


def _parse_rss_xml(raw_bytes: bytes, source: Source) -> list[ArticleCandidate]:
    root = ET.fromstring(raw_bytes)
    candidates: list[ArticleCandidate] = []
    for item in root.findall(".//item"):
        title = _text(item, "title")
        url = _text(item, "link")
        if not title or not url:
            continue
        published_at = parse_datetime(_text(item, "pubDate"))
        canonical_url = canonicalize_url(url)
        candidates.append(
            ArticleCandidate(
                title=html.unescape(title),
                url=url,
                source_id=source.id,
                canonical_url=canonical_url,
                content_hash=content_hash(title, published_at, source.id),
                published_at=published_at,
                discovered_at=utc_now(),
                summary=_text(item, "description"),
                language=source.language,
                tags=source.tags,
                raw_metadata={"adapter": "rss"},
            )
        )
    return candidates


def _text(node: ET.Element, name: str) -> str | None:
    child = node.find(name)
    if child is None or child.text is None:
        return None
    return child.text.strip()
