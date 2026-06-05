from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from crawling_agent.extraction import ArticleLLMPayload


DEFAULT_RELEVANCE_FILTER_MODEL = "gpt-4o-mini"
DEFAULT_RELEVANCE_FILTER_CONFIDENCE_THRESHOLD = 0.7
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
ALLOWED_RELEVANCE_TOPICS = frozenset({"speech_ai", "conversational_ai"})


class RelevanceFilterConfigurationError(RuntimeError):
    pass


class RelevanceFilterResponseError(ValueError):
    pass


class RelevanceClient(Protocol):
    def classify(self, *, model: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        pass


@dataclass(frozen=True)
class RelevanceFilterConfig:
    openai_api_key: str | None
    model: str = DEFAULT_RELEVANCE_FILTER_MODEL
    confidence_threshold: float = DEFAULT_RELEVANCE_FILTER_CONFIDENCE_THRESHOLD


@dataclass(frozen=True)
class ArticleRelevanceDecision:
    article_id: int
    is_relevant: bool
    topic: str | None
    confidence: float
    reason: str
    reject_reason: str | None = None

    def passes_threshold(self, threshold: float) -> bool:
        return self.is_relevant and self.confidence >= threshold

    def to_dict(self) -> dict[str, Any]:
        return {
            "article_id": self.article_id,
            "is_relevant": self.is_relevant,
            "topic": self.topic,
            "confidence": self.confidence,
            "reason": self.reason,
            "reject_reason": self.reject_reason,
        }


class OpenAIRelevanceClient:
    def __init__(self, *, api_key: str, timeout_seconds: float = 30.0) -> None:
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    def classify(self, *, model: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = httpx.post(
            OPENAI_RESPONSES_URL,
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": model,
                "input": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                "text": {"format": {"type": "json_object"}},
            },
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        data = response.json()
        return _extract_response_json(data)


class RelevanceFilterAgent:
    def __init__(self, *, config: RelevanceFilterConfig, client: RelevanceClient | None = None) -> None:
        if not config.openai_api_key:
            raise RelevanceFilterConfigurationError("OPENAI_API_KEY is required for relevance filter")
        self.config = config
        self.client = client or OpenAIRelevanceClient(api_key=config.openai_api_key)

    def classify(self, payload: ArticleLLMPayload) -> ArticleRelevanceDecision:
        data = self.client.classify(
            model=self.config.model,
            prompt=build_relevance_prompt(),
            payload=payload.to_dict(),
        )
        return _build_relevance_decision(payload.article_id, data)


def build_relevance_prompt() -> str:
    return (
        "Classify whether the article is in scope for an MVP news video about Speech AI "
        "or Conversational AI. Accept only articles mainly about speech recognition, "
        "text-to-speech, voice agents, voice assistants, chatbots, AI assistants, "
        "conversational agents, or related product/model updates. Reject generic AI, "
        "hardware, policy, funding, or unrelated technology stories unless the article "
        "directly connects them to Speech AI or Conversational AI. Return strict JSON "
        "with keys: is_relevant boolean, topic string|null using speech_ai or "
        "conversational_ai, confidence number from 0 to 1, reason string, "
        "reject_reason string|null."
    )


def _extract_response_json(data: dict[str, Any]) -> dict[str, Any]:
    text = data.get("output_text")
    if isinstance(text, str) and text.strip():
        return json.loads(text)
    for item in data.get("output", []):
        for content in item.get("content", []):
            text = content.get("text")
            if isinstance(text, str) and text.strip():
                return json.loads(text)
    raise ValueError("OpenAI response did not contain JSON text")


def _build_relevance_decision(article_id: int, data: dict[str, Any]) -> ArticleRelevanceDecision:
    is_relevant = _parse_bool(data.get("is_relevant"), field_name="is_relevant")
    topic = _optional_clean_text(data.get("topic"))
    if topic is not None and topic not in ALLOWED_RELEVANCE_TOPICS:
        raise RelevanceFilterResponseError("topic must be speech_ai, conversational_ai, or null")
    if is_relevant and topic is None:
        raise RelevanceFilterResponseError("topic is required when is_relevant is true")

    confidence = _parse_confidence(data.get("confidence"))
    reason = _clean_text(data.get("reason"))
    if not reason:
        raise RelevanceFilterResponseError("reason is required")

    return ArticleRelevanceDecision(
        article_id=article_id,
        is_relevant=is_relevant,
        topic=topic,
        confidence=confidence,
        reason=reason,
        reject_reason=_optional_clean_text(data.get("reject_reason")),
    )


def _parse_bool(value: Any, *, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise RelevanceFilterResponseError(f"{field_name} must be a boolean")
    return value


def _parse_confidence(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise RelevanceFilterResponseError("confidence must be a number from 0 to 1")
    confidence = float(value)
    if confidence < 0.0 or confidence > 1.0:
        raise RelevanceFilterResponseError("confidence must be a number from 0 to 1")
    return confidence


def _optional_clean_text(value: Any) -> str | None:
    text = _clean_text(value)
    return text or None


def _clean_text(value: Any) -> str:
    return str(value or "").strip()
