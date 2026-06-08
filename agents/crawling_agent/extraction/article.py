from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from crawling_agent.ingestion.fetch import WebFetcher
from crawling_agent.storage import LocalObjectStore, Repository


MIN_EXTRACTED_BODY_CHARS = 500


@dataclass(frozen=True)
class ArticleExtractionResult:
    selected_count: int
    extracted_count: int
    failed_count: int


class ArticleExtractionService:
    def __init__(
        self,
        *,
        repository: Repository,
        object_store: LocalObjectStore,
        fetcher: WebFetcher,
        run_id: str,
    ) -> None:
        self.repository = repository
        self.object_store = object_store
        self.fetcher = fetcher
        self.run_id = run_id

    def extract_pending(self, limit: int = 20) -> ArticleExtractionResult:
        articles = self.repository.list_articles_pending_extraction(limit)
        extracted_count = 0
        failed_count = 0
        for article in articles:
            try:
                self._extract_article(article)
                extracted_count += 1
            except Exception as exc:
                failed_count += 1
                self.repository.merge_article_raw_metadata(
                    int(article["id"]),
                    {
                        "extraction": {
                            "engine": "trafilatura",
                            "status": "failed",
                            "error": str(exc),
                        }
                    },
                )
        return ArticleExtractionResult(
            selected_count=len(articles),
            extracted_count=extracted_count,
            failed_count=failed_count,
        )

    def _extract_article(self, article: dict[str, Any]) -> None:
        response = self.fetcher.fetch(article["url"])
        raw_payload_ref = self._record_raw_html(article, response.body, response.url)
        extracted: ExtractedArticle | None = None
        extraction_error: Exception | None = None
        try:
            extracted = extract_article_html(response.body, url=response.url)
        except Exception as exc:
            extraction_error = exc

        output = normalize_extraction_output(
            title=article.get("title"),
            summary=article.get("summary"),
            content_text=article.get("content_text"),
            published_at=article.get("published_at"),
            url=article["url"],
            source_id=article["source_id"],
            raw_payload_ref=raw_payload_ref,
            raw_metadata=dict(article.get("raw_metadata") or {}),
            extracted=extracted,
            extraction_error=extraction_error,
        )
        self.repository.update_article_extraction(
            int(article["id"]),
            title=output.title,
            content_text=output.content_text,
            summary=output.summary,
            language=(extracted.language if extracted else None) or article.get("language"),
            raw_metadata=output.raw_metadata,
        )

    def _record_raw_html(self, article: dict[str, Any], body: bytes, url: str) -> str:
        stored = self.object_store.put(
            body,
            source_id=article["source_id"],
            payload_type="article_html",
            run_id=self.run_id,
            content_type="text/html",
            url=url,
        )
        self.repository.insert_raw_payload(
            run_id=self.run_id,
            source_id=article["source_id"],
            payload_type="article_html",
            url=url,
            object_key=stored.object_key,
            content_type=stored.content_type,
            sha256=stored.sha256,
            byte_size=stored.byte_size,
            storage_backend=stored.storage_backend,
        )
        return stored.object_key


@dataclass(frozen=True)
class ExtractedArticle:
    text: str
    summary: str | None = None
    language: str | None = None
    metadata: dict[str, Any] | None = None


@dataclass(frozen=True)
class NormalizedExtractionOutput:
    title: str
    summary: str
    content_text: str
    published_at: Any
    url: str
    source_id: str
    raw_payload_ref: str
    raw_metadata: dict[str, Any]


def normalize_extraction_output(
    *,
    title: Any,
    summary: Any,
    content_text: Any,
    published_at: Any,
    url: str,
    source_id: str,
    raw_payload_ref: str,
    raw_metadata: dict[str, Any],
    extracted: ExtractedArticle | None,
    extraction_error: Exception | None = None,
    min_body_chars: int = MIN_EXTRACTED_BODY_CHARS,
) -> NormalizedExtractionOutput:
    metadata = dict(extracted.metadata or {}) if extracted else {}
    extracted_text = _clean_text(extracted.text if extracted else None)
    feed_summary = _clean_text(summary) or _clean_text(content_text)

    fallback_reason: str | None = None
    if extracted_text and len(extracted_text) >= min_body_chars:
        normalized_text = extracted_text
        status = "success"
        content_source = "trafilatura_body"
    else:
        if not feed_summary:
            raise ValueError("No usable article body or summary")
        normalized_text = feed_summary
        status = "fallback"
        content_source = "rss_summary"
        fallback_reason = "missing_body" if not extracted_text else "body_too_short"

    normalized_title = _clean_text(metadata.get("title")) or _clean_text(title)
    if not normalized_title:
        raise ValueError("No usable article title")
    normalized_summary = _clean_text(extracted.summary if extracted else None) or feed_summary or _summary_from_text(normalized_text)
    normalized_ref = _clean_text(raw_payload_ref)
    if not normalized_ref:
        raise ValueError("No raw payload reference")

    next_metadata = dict(raw_metadata)
    next_metadata["raw_payload_ref"] = normalized_ref
    extraction_metadata: dict[str, Any] = {
        "engine": "trafilatura",
        "status": status,
        "content_source": content_source,
        "metadata": metadata,
    }
    if fallback_reason:
        extraction_metadata["fallback_reason"] = fallback_reason
    if extraction_error is not None:
        extraction_metadata["error"] = str(extraction_error)
    next_metadata["extraction"] = extraction_metadata

    return NormalizedExtractionOutput(
        title=normalized_title,
        summary=normalized_summary,
        content_text=normalized_text,
        published_at=published_at,
        url=url,
        source_id=source_id,
        raw_payload_ref=normalized_ref,
        raw_metadata=next_metadata,
    )


def extract_article_html(body: bytes, *, url: str) -> ExtractedArticle:
    try:
        import trafilatura
    except ModuleNotFoundError as exc:
        raise RuntimeError("trafilatura is required for article extraction") from exc

    html = body.decode("utf-8", errors="replace")
    payload = trafilatura.extract(html, url=url, output_format="json", with_metadata=True)
    if not payload:
        raise ValueError("Trafilatura could not extract article text")
    data = json.loads(payload)
    text = str(data.get("text") or "").strip()
    if not text:
        raise ValueError("Trafilatura extracted empty article text")
    metadata = {key: value for key, value in data.items() if key != "text" and value not in (None, "")}
    return ExtractedArticle(
        text=text,
        summary=metadata.get("description"),
        language=metadata.get("language"),
        metadata=metadata,
    )


def _clean_text(value: Any) -> str:
    return str(value or "").strip()


def _summary_from_text(text: str, limit: int = 300) -> str:
    return text[:limit].strip()
