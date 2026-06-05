from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable


DEFAULT_CONTENT_TEXT_LIMIT = 3000
TOPIC_KEYWORDS = (
    "speech",
    "voice",
    "audio",
    "tts",
    "asr",
    "chatbot",
    "conversation",
    "conversational",
    "assistant",
    "dialogue",
)


@dataclass(frozen=True)
class ArticleLLMReviewPayload:
    article_id: int
    title: str
    summary: str | None
    source_id: str
    url: str
    published_at: str | None
    content_text: str = ""
    canonical_url: str | None = None
    language: str | None = None
    author: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    raw_payload_ref: str | None = None

    @property
    def full_text(self) -> str:
        return self.content_text

    def to_dict(self) -> dict[str, Any]:
        if self.canonical_url or self.language or self.author or self.metadata or self.raw_payload_ref:
            return {
                "article_id": self.article_id,
                "source_id": self.source_id,
                "url": self.url,
                "canonical_url": self.canonical_url,
                "title": self.title,
                "summary": self.summary,
                "published_at": self.published_at,
                "language": self.language,
                "author": self.author,
                "full_text": self.full_text,
                "metadata": self.metadata,
                "raw_payload_ref": self.raw_payload_ref,
            }
        return {
            "article_id": self.article_id,
            "title": self.title,
            "summary": self.summary,
            "source_id": self.source_id,
            "url": self.url,
            "published_at": self.published_at,
            "content_text": self.content_text,
        }


ArticleLLMPayload = ArticleLLMReviewPayload


def build_llm_relevance_payload(
    article: dict[str, Any],
    *,
    content_text_limit: int = DEFAULT_CONTENT_TEXT_LIMIT,
) -> ArticleLLMReviewPayload | None:
    content_text = _clean_text(article.get("content_text"))
    if not content_text:
        return None

    title = _clean_text(article.get("title"))
    source_id = _clean_text(article.get("source_id"))
    url = _clean_text(article.get("url"))
    if not title or not source_id or not url:
        return None

    raw_metadata = article.get("raw_metadata")
    metadata = _safe_metadata(raw_metadata if isinstance(raw_metadata, dict) else {})
    raw_payload_ref = _optional_clean_text(raw_metadata.get("raw_payload_ref")) if isinstance(raw_metadata, dict) else None

    return ArticleLLMReviewPayload(
        article_id=int(article["id"]),
        title=title,
        summary=_optional_clean_text(article.get("summary")),
        source_id=source_id,
        url=url,
        canonical_url=_optional_clean_text(article.get("canonical_url")),
        published_at=_optional_clean_text(article.get("published_at")),
        language=_optional_clean_text(article.get("language")),
        author=_optional_clean_text(article.get("author")),
        content_text=_truncate_for_llm(content_text, content_text_limit),
        metadata=metadata,
        raw_payload_ref=raw_payload_ref,
    )


def build_llm_relevance_payloads(
    articles: Iterable[dict[str, Any]],
    *,
    content_text_limit: int = DEFAULT_CONTENT_TEXT_LIMIT,
) -> list[ArticleLLMReviewPayload]:
    payloads: list[ArticleLLMReviewPayload] = []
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


def _truncate_for_llm(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit < 80:
        return text[:limit]

    lowered = text.lower()
    keyword_index = min((lowered.find(keyword) for keyword in TOPIC_KEYWORDS if keyword in lowered), default=-1)
    if keyword_index < 0 or keyword_index < limit:
        return text[:limit]

    head_budget = max(40, limit // 2)
    tail_budget = max(40, limit - head_budget - 12)
    context_start = max(0, keyword_index - tail_budget // 3)
    context = text[context_start : context_start + tail_budget].strip()
    head = text[:head_budget].strip()
    return f"{head}\n...\n{context}"[:limit]


def _safe_metadata(raw_metadata: dict[str, Any]) -> dict[str, Any]:
    allowed_keys = ("top_image_url", "source_quality", "entities")
    metadata: dict[str, Any] = {}
    for key in allowed_keys:
        if key in raw_metadata:
            metadata[key] = raw_metadata[key]
    return metadata
