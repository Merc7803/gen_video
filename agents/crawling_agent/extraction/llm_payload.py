from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


DEFAULT_CONTENT_TEXT_LIMIT = 3000


@dataclass(frozen=True)
class ArticleLLMPayload:
    article_id: int
    title: str
    summary: str | None
    source_id: str
    url: str
    published_at: str | None
    content_text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "article_id": self.article_id,
            "title": self.title,
            "summary": self.summary,
            "source_id": self.source_id,
            "url": self.url,
            "published_at": self.published_at,
            "content_text": self.content_text,
        }


def build_llm_relevance_payload(
    article: dict[str, Any],
    *,
    content_text_limit: int = DEFAULT_CONTENT_TEXT_LIMIT,
) -> ArticleLLMPayload | None:
    content_text = _clean_text(article.get("content_text"))
    if not content_text:
        return None

    title = _clean_text(article.get("title"))
    source_id = _clean_text(article.get("source_id"))
    url = _clean_text(article.get("url"))
    if not title or not source_id or not url:
        return None

    return ArticleLLMPayload(
        article_id=int(article["id"]),
        title=title,
        summary=_optional_clean_text(article.get("summary")),
        source_id=source_id,
        url=url,
        published_at=_optional_clean_text(article.get("published_at")),
        content_text=content_text[:content_text_limit],
    )


def build_llm_relevance_payloads(
    articles: Iterable[dict[str, Any]],
    *,
    content_text_limit: int = DEFAULT_CONTENT_TEXT_LIMIT,
) -> list[ArticleLLMPayload]:
    payloads: list[ArticleLLMPayload] = []
    for article in articles:
        payload = build_llm_relevance_payload(article, content_text_limit=content_text_limit)
        if payload is not None:
            payloads.append(payload)
    return payloads


def _optional_clean_text(value: Any) -> str | None:
    text = _clean_text(value)
    return text or None


def _clean_text(value: Any) -> str:
    return str(value or "").strip()
