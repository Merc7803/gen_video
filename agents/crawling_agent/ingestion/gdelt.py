from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
from typing import Any

from crawling_agent.domain import ArticleCandidate, Source, utc_now
from crawling_agent.extraction import canonicalize_url, content_hash, parse_datetime
from crawling_agent.ingestion.base import RateLimitError, RawPayloadContext, SourceAdapter, SourceFetchError
from crawling_agent.ingestion.fetch import FetchPolicy, WebFetcher
from crawling_agent.ingestion.url_safety import Resolver, default_resolver


class GDELTAdapter(SourceAdapter):
    endpoint = "https://api.gdeltproject.org/api/v2/doc/doc"

    def __init__(
        self,
        timeout_seconds: float = 20.0,
        user_agent: str = "CrawlingAgent/0.1",
        max_records: int = 20,
        opener: Any | None = None,
        resolver: Resolver = default_resolver,
        max_redirects: int = 5,
        max_response_bytes: int = 2_000_000,
        respect_robots: bool = True,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent
        self.max_records = max_records
        self.fetcher = WebFetcher(
            policy=FetchPolicy(
                timeout_seconds=timeout_seconds,
                user_agent=user_agent,
                retries=0,
                backoff_seconds=0,
                max_redirects=max_redirects,
                max_response_bytes=max_response_bytes,
                respect_robots=respect_robots,
            ),
            opener=opener,
            resolver=resolver,
        )

    def fetch(self, source: Source, context: RawPayloadContext | None = None) -> list[ArticleCandidate]:
        if not source.query:
            raise ValueError(f"GDELT source {source.id} is missing query")
        params = {
            "query": source.query,
            "mode": "artlist",
            "format": "json",
            "maxrecords": str(int(source.metadata.get("max_records", self.max_records))),
            "sort": "hybridrel",
        }
        url = f"{self.endpoint}?{urllib.parse.urlencode(params)}"
        payload = self._fetch_json(url, source, context)
        return parse_gdelt_payload(payload, source)

    def _fetch_json(self, url: str, source: Source, context: RawPayloadContext | None = None) -> dict[str, Any]:
        retries = int(source.metadata.get("retries", 2))
        backoff_seconds = float(source.metadata.get("backoff_seconds", 5))
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                response = self.fetcher.fetch(url)
                if response.status == 429:
                    retry_after = None
                    last_error = RateLimitError(
                        f"GDELT rate limited source {source.id}; retry_after=unknowns",
                        retry_after_seconds=retry_after,
                    )
                    if attempt < retries:
                        time.sleep(backoff_seconds * (attempt + 1))
                        continue
                    raise last_error
                if response.status >= 400:
                    raise SourceFetchError(f"GDELT HTTP {response.status} for source {source.id}")
                if context is not None:
                    context.record(
                        source_id=source.id,
                        payload_type="gdelt_json",
                        url=url,
                        body=response.body,
                        content_type="application/json",
                    )
                body = response.body.decode("utf-8", errors="replace")
                try:
                    return json.loads(body)
                except json.JSONDecodeError as exc:
                    snippet = body[:160].replace("\n", " ").replace("\r", " ")
                    raise SourceFetchError(f"GDELT returned non-JSON response for source {source.id}: {snippet}") from exc
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    retry_after = _retry_after_seconds(exc)
                    last_error = RateLimitError(
                        f"GDELT rate limited source {source.id}; retry_after={retry_after or 'unknown'}s",
                        retry_after_seconds=retry_after,
                    )
                    if attempt < retries:
                        time.sleep(min(retry_after or backoff_seconds * (attempt + 1), 60))
                        continue
                    raise last_error from exc
                last_error = SourceFetchError(f"GDELT HTTP {exc.code} for source {source.id}: {exc.reason}")
                raise last_error from exc
            except urllib.error.URLError as exc:
                last_error = SourceFetchError(f"GDELT network error for source {source.id}: {exc.reason}")
                if attempt < retries:
                    time.sleep(backoff_seconds * (attempt + 1))
                    continue
                raise last_error from exc
        raise SourceFetchError(f"GDELT fetch failed for source {source.id}: {last_error}")


def _retry_after_seconds(exc: urllib.error.HTTPError) -> int | None:
    value = exc.headers.get("Retry-After")
    if not value:
        return None
    try:
        return max(0, int(value))
    except ValueError:
        return None


def parse_gdelt_payload(payload: dict[str, Any], source: Source) -> list[ArticleCandidate]:
    candidates: list[ArticleCandidate] = []
    for article in payload.get("articles", []):
        url = article.get("url")
        title = article.get("title")
        if not url or not title:
            continue
        published_at = parse_datetime(article.get("seendate"))
        canonical_url = canonicalize_url(url)
        candidates.append(
            ArticleCandidate(
                title=str(title).strip(),
                url=str(url).strip(),
                source_id=source.id,
                canonical_url=canonical_url,
                content_hash=content_hash(str(title), published_at, source.id),
                published_at=published_at,
                discovered_at=utc_now(),
                summary=article.get("snippet"),
                language=source.language or article.get("language"),
                tags=source.tags,
                raw_metadata={
                    "adapter": "gdelt",
                    "domain": article.get("domain"),
                    "source_country": article.get("sourcecountry"),
                },
            )
        )
    return candidates
