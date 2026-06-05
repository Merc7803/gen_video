from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from crawling_agent.extraction import ArticleLLMPayload


DEFAULT_RELEVANCE_FILTER_MODEL = "gpt-4o-mini"
DEFAULT_RELEVANCE_FILTER_CONFIDENCE_THRESHOLD = 0.7
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
ALLOWED_RELEVANCE_TOPICS = frozenset({"speech_ai", "conversational_ai"})
ALLOWED_TOPIC_SCOPES = frozenset({"speech_ai", "conversational_ai", "both", "out_of_scope"})
ALLOWED_RELEVANCE_LEVELS = frozenset({"primary_relevant", "secondary_relevant", "out_of_scope"})
TRANSIENT_OPENAI_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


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
    topic_scope: str = "out_of_scope"
    relevance_level: str = "out_of_scope"
    matched_evidence: list[str] = field(default_factory=list)

    def passes_threshold(self, threshold: float) -> bool:
        return (
            self.is_relevant
            and self.relevance_level == "primary_relevant"
            and bool(self.matched_evidence)
            and self.confidence >= threshold
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "article_id": self.article_id,
            "is_relevant": self.is_relevant,
            "topic": self.topic,
            "confidence": self.confidence,
            "reason": self.reason,
            "reject_reason": self.reject_reason,
            "topic_scope": self.topic_scope,
            "relevance_level": self.relevance_level,
            "matched_evidence": list(self.matched_evidence),
        }


class OpenAIRelevanceClient:
    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 30.0,
        max_attempts: int = 2,
        retry_delay_seconds: float = 0.5,
    ) -> None:
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max(1, max_attempts)
        self.retry_delay_seconds = max(0.0, retry_delay_seconds)

    def classify(self, *, model: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(1, self.max_attempts + 1):
            try:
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
            except (httpx.HTTPStatusError, httpx.TimeoutException) as exc:
                if attempt >= self.max_attempts or not _is_retryable_openai_error(exc):
                    raise
                if self.retry_delay_seconds:
                    time.sleep(self.retry_delay_seconds)
        raise RuntimeError("OpenAI relevance classification exhausted retry attempts")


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
        "or voice-focused Conversational AI. You will receive a structured full-article payload. "
        "The MVP scope is voice/audio/speech AI only. "
        "Accept as primary_relevant only articles mainly about speech recognition, "
        "text-to-speech, speech synthesis, transcription, realtime audio models, "
        "voice agents, voice assistants, or voice conversation systems. "
        "Conversational AI is in scope only when the article directly involves "
        "voice/audio/speech interaction. Reject text-only chatbots, generic AI assistants, "
        "agent frameworks, LLM platforms, hardware, policy, funding, or unrelated technology stories "
        "unless the article directly connects them to Speech AI or voice-focused Conversational AI. Use secondary_relevant "
        "when the article only briefly mentions the topic; secondary items must not enter "
        "ranking. Return strict JSON with keys: is_relevant boolean, topic string|null using speech_ai or "
        "conversational_ai, confidence number from 0 to 1, reason string, "
        "reject_reason string|null, topic_scope string using speech_ai, conversational_ai, both, "
        "or out_of_scope, relevance_level string using primary_relevant, secondary_relevant, "
        "or out_of_scope, and matched_evidence array of exact short snippets from the article. "
        "A primary_relevant article must include at least one matched_evidence snippet."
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


def _is_retryable_openai_error(exc: httpx.HTTPStatusError | httpx.TimeoutException) -> bool:
    if isinstance(exc, httpx.TimeoutException):
        return True
    return exc.response.status_code in TRANSIENT_OPENAI_STATUS_CODES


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
    topic_scope = _clean_text(data.get("topic_scope")) or ("out_of_scope" if not is_relevant else topic or "")
    if topic_scope not in ALLOWED_TOPIC_SCOPES:
        raise RelevanceFilterResponseError("topic_scope must be speech_ai, conversational_ai, both, or out_of_scope")
    relevance_level = _clean_text(data.get("relevance_level")) or ("primary_relevant" if is_relevant else "out_of_scope")
    if relevance_level not in ALLOWED_RELEVANCE_LEVELS:
        raise RelevanceFilterResponseError("relevance_level must be primary_relevant, secondary_relevant, or out_of_scope")
    if relevance_level == "out_of_scope" and is_relevant:
        raise RelevanceFilterResponseError("out_of_scope relevance_level cannot be relevant")
    matched_evidence = _parse_matched_evidence(data.get("matched_evidence"))
    if is_relevant and relevance_level == "primary_relevant" and not matched_evidence:
        raise RelevanceFilterResponseError("matched_evidence is required for primary relevant articles")

    return ArticleRelevanceDecision(
        article_id=article_id,
        is_relevant=is_relevant,
        topic=topic,
        confidence=confidence,
        reason=reason,
        reject_reason=_optional_clean_text(data.get("reject_reason")),
        topic_scope=topic_scope,
        relevance_level=relevance_level,
        matched_evidence=matched_evidence,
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


def _parse_matched_evidence(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise RelevanceFilterResponseError("matched_evidence must be an array")
    evidence = [_clean_text(item) for item in value if _clean_text(item)]
    return evidence


def _optional_clean_text(value: Any) -> str | None:
    text = _clean_text(value)
    return text or None


def _clean_text(value: Any) -> str:
    return str(value or "").strip()
