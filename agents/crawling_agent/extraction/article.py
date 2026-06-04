from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from crawling_agent.ingestion.fetch import WebFetcher
from crawling_agent.storage import LocalObjectStore, Repository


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
        self._record_raw_html(article, response.body, response.url)
        extracted = extract_article_html(response.body, url=response.url)
        raw_metadata = dict(article.get("raw_metadata") or {})
        raw_metadata["extraction"] = {
            "engine": "trafilatura",
            "status": "success",
            "metadata": extracted.metadata,
        }
        self.repository.update_article_extraction(
            int(article["id"]),
            content_text=extracted.text,
            summary=extracted.summary or article.get("summary"),
            language=extracted.language or article.get("language"),
            raw_metadata=raw_metadata,
        )

    def _record_raw_html(self, article: dict[str, Any], body: bytes, url: str) -> None:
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


@dataclass(frozen=True)
class ExtractedArticle:
    text: str
    summary: str | None = None
    language: str | None = None
    metadata: dict[str, Any] | None = None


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
