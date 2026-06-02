from __future__ import annotations

import html
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

from crawling_agent.domain import ArticleCandidate, Source, utc_now
from crawling_agent.extraction import canonicalize_url, content_hash, parse_datetime
from crawling_agent.ingestion.base import SourceAdapter


class RSSAdapter(SourceAdapter):
    def __init__(self, timeout_seconds: float = 20.0, user_agent: str = "CrawlingAgent/0.1") -> None:
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent

    def fetch(self, source: Source) -> list[ArticleCandidate]:
        if not source.url:
            raise ValueError(f"RSS source {source.id} is missing url")
        raw_bytes = self._download(source.url)
        return parse_rss_bytes(raw_bytes, source)

    def _download(self, url: str) -> bytes:
        request = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            return response.read()


def parse_rss_bytes(raw_bytes: bytes, source: Source) -> list[ArticleCandidate]:
    try:
        import feedparser

        parsed = feedparser.parse(raw_bytes)
        return [_candidate_from_feedparser_entry(entry, source) for entry in parsed.entries if getattr(entry, "link", None)]
    except ModuleNotFoundError:
        return _parse_rss_xml(raw_bytes, source)


def _candidate_from_feedparser_entry(entry: Any, source: Source) -> ArticleCandidate:
    title = html.unescape(str(getattr(entry, "title", "")).strip())
    url = str(getattr(entry, "link")).strip()
    published_at = parse_datetime(getattr(entry, "published", None) or getattr(entry, "updated", None))
    canonical_url = canonicalize_url(url)
    return ArticleCandidate(
        title=title,
        url=url,
        source_id=source.id,
        canonical_url=canonical_url,
        content_hash=content_hash(title, published_at, source.id),
        published_at=published_at,
        discovered_at=utc_now(),
        summary=getattr(entry, "summary", None),
        language=source.language,
        tags=source.tags,
        raw_metadata={"adapter": "rss", "id": getattr(entry, "id", None)},
    )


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
