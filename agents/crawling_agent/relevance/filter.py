from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from crawling_agent.extraction import ArticleLLMPayload
from crawling_agent.storage.llm_runs import LLMRunRecord, LLMRunStore


DEFAULT_RELEVANCE_FILTER_MODEL = "gpt-4o-mini"
DEFAULT_RELEVANCE_FILTER_CONFIDENCE_THRESHOLD = 0.7
DEFAULT_RELEVANCE_FILTER_MODE = "llm"
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
ALLOWED_RELEVANCE_TOPICS = frozenset({"speech_ai", "conversational_ai"})
ALLOWED_TOPIC_SCOPES = frozenset({"speech_ai", "conversational_ai", "both", "out_of_scope"})
ALLOWED_RELEVANCE_LEVELS = frozenset({"primary_relevant", "secondary_relevant", "out_of_scope"})
ALLOWED_RELEVANCE_DECISIONS = frozenset({"accept", "reject"})
ALLOWED_RELEVANCE_FILTER_MODES = frozenset({"llm", "keyword"})
TRANSIENT_OPENAI_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
SPEECH_KEYWORDS = (
    "speech ai",
    "speech recognition",
    "speech-to-text",
    "speech to text",
    "asr",
    "transcription",
    "transcribe",
    "text-to-speech",
    "text to speech",
    "tts",
    "speech synthesis",
    "voice ai",
    "audio ai",
    "audio model",
    "realtime audio",
)
VOICE_CONVERSATION_KEYWORDS = (
    "voice agent",
    "voice agents",
    "voice interface",
    "voice assistant",
    "voice assistants",
    "voice conversation",
    "spoken dialogue",
    "phone conversation",
    "phone calls",
    "customer calls",
)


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
    mode: str = DEFAULT_RELEVANCE_FILTER_MODE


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
        if config.mode not in ALLOWED_RELEVANCE_FILTER_MODES:
            raise RelevanceFilterConfigurationError("RELEVANCE_FILTER_MODE must be llm or keyword")
        if not config.openai_api_key:
            raise RelevanceFilterConfigurationError("OPENAI_API_KEY is required for relevance filter")
        self.config = config
        self.client = client or OpenAIRelevanceClient(api_key=config.openai_api_key)

    def classify(
        self,
        payload: ArticleLLMPayload,
        *,
        run_id: str | None = None,
        item_id: str | None = None,
        audit_store: LLMRunStore | None = None,
    ) -> ArticleRelevanceDecision:
        prompt = build_relevance_prompt()
        prompt_input = payload.to_dict()
        started = time.perf_counter()
        data: dict[str, Any] | None = None
        try:
            data = self.client.classify(
                model=self.config.model,
                prompt=prompt,
                payload=prompt_input,
            )
            decision = _build_relevance_decision(payload.article_id, data)
        except Exception as exc:
            if audit_store and run_id:
                audit_store.record(
                    LLMRunRecord(
                        run_id=run_id,
                        agent="relevance_filter",
                        item_id=item_id or str(payload.article_id),
                        model=self.config.model,
                        prompt_input=prompt_input,
                        raw_response=data or {},
                        normalized_output=None,
                        validation={
                            "ok": False,
                            "errors": [str(exc)],
                            "error_type": type(exc).__name__,
                        },
                        latency_ms=int((time.perf_counter() - started) * 1000),
                    )
                )
            raise
        if audit_store and run_id:
            audit_store.record(
                LLMRunRecord(
                    run_id=run_id,
                    agent="relevance_filter",
                    item_id=item_id or str(payload.article_id),
                    model=self.config.model,
                    prompt_input=prompt_input,
                    raw_response=data,
                    normalized_output={"decision": "accept" if decision.is_relevant else "reject", **decision.to_dict()},
                    validation={"ok": True, "errors": []},
                    latency_ms=int((time.perf_counter() - started) * 1000),
                )
            )
        return decision


class KeywordRelevanceFilterAgent:
    def classify(self, payload: ArticleLLMPayload) -> ArticleRelevanceDecision:
        text = " ".join([payload.title, payload.summary or "", payload.full_text]).lower()
        speech_matches = _matched_keywords(text, SPEECH_KEYWORDS)
        conversation_matches = _matched_keywords(text, VOICE_CONVERSATION_KEYWORDS)
        evidence = _keyword_evidence(payload, speech_matches + conversation_matches)
        is_relevant = bool(evidence)
        topic_scope = _keyword_topic_scope(speech_matches, conversation_matches)
        topic = _topic_from_scope(topic_scope)
        reject_reason = None if is_relevant else "generic_ai_without_voice_scope"
        confidence = min(0.92, 0.74 + len(evidence) * 0.04) if is_relevant else 0.2
        return ArticleRelevanceDecision(
            article_id=payload.article_id,
            is_relevant=is_relevant,
            topic=topic,
            confidence=confidence,
            reason=(
                "Keyword fallback matched voice/speech scope."
                if is_relevant
                else "Keyword fallback found no voice/speech scope."
            ),
            reject_reason=reject_reason,
            topic_scope=topic_scope,
            relevance_level="primary_relevant" if is_relevant else "out_of_scope",
            matched_evidence=evidence,
        )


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
        "ranking. Return strict JSON with exactly these keys: decision string using accept or reject, "
        "reason string, matched_evidence array of exact short snippets from the article, "
        "confidence number from 0 to 1, topic_scope string using speech_ai, conversational_ai, both, "
        "or out_of_scope, and reject_reason string|null. You may also include relevance_level using "
        "primary_relevant, secondary_relevant, or out_of_scope. "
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
    decision = _clean_text(data.get("decision"))
    if decision not in ALLOWED_RELEVANCE_DECISIONS:
        raise RelevanceFilterResponseError("decision must be accept or reject")
    is_relevant = decision == "accept"
    topic_scope = _clean_text(data.get("topic_scope"))
    if topic_scope not in ALLOWED_TOPIC_SCOPES:
        raise RelevanceFilterResponseError("topic_scope must be speech_ai, conversational_ai, both, or out_of_scope")
    topic = _optional_clean_text(data.get("topic")) or _topic_from_scope(topic_scope)
    if topic is not None and topic not in ALLOWED_RELEVANCE_TOPICS:
        raise RelevanceFilterResponseError("topic must be speech_ai, conversational_ai, or null")
    if is_relevant and topic is None:
        raise RelevanceFilterResponseError("topic is required when is_relevant is true")

    confidence = _parse_confidence(data.get("confidence"))
    reason = _clean_text(data.get("reason"))
    if not reason:
        raise RelevanceFilterResponseError("reason is required")
    relevance_level = _clean_text(data.get("relevance_level")) or ("primary_relevant" if is_relevant else "out_of_scope")
    if relevance_level not in ALLOWED_RELEVANCE_LEVELS:
        raise RelevanceFilterResponseError("relevance_level must be primary_relevant, secondary_relevant, or out_of_scope")
    if relevance_level == "out_of_scope" and is_relevant:
        raise RelevanceFilterResponseError("out_of_scope relevance_level cannot be relevant")
    matched_evidence = _parse_matched_evidence(data.get("matched_evidence"))
    if is_relevant and relevance_level == "primary_relevant" and not matched_evidence:
        raise RelevanceFilterResponseError("matched_evidence is required for primary relevant articles")
    reject_reason = _optional_clean_text(data.get("reject_reason"))
    if not is_relevant and not reject_reason:
        raise RelevanceFilterResponseError("reject_reason is required when decision is reject")

    return ArticleRelevanceDecision(
        article_id=article_id,
        is_relevant=is_relevant,
        topic=topic,
        confidence=confidence,
        reason=reason,
        reject_reason=reject_reason,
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


def _topic_from_scope(topic_scope: str) -> str | None:
    if topic_scope == "speech_ai":
        return "speech_ai"
    if topic_scope == "conversational_ai":
        return "conversational_ai"
    if topic_scope == "both":
        return "speech_ai"
    return None


def _keyword_topic_scope(speech_matches: list[str], conversation_matches: list[str]) -> str:
    if speech_matches and conversation_matches:
        return "both"
    if speech_matches:
        return "speech_ai"
    if conversation_matches:
        return "conversational_ai"
    return "out_of_scope"


def _matched_keywords(text: str, keywords: tuple[str, ...]) -> list[str]:
    return [keyword for keyword in keywords if keyword in text]


def _keyword_evidence(payload: ArticleLLMPayload, keywords: list[str]) -> list[str]:
    if not keywords:
        return []
    source_text = " ".join([payload.title, payload.summary or "", payload.full_text])
    sentences = [part.strip() for part in source_text.replace("\n", " ").split(".") if part.strip()]
    evidence: list[str] = []
    for keyword in keywords:
        for sentence in sentences:
            if keyword in sentence.lower() and sentence not in evidence:
                evidence.append(sentence[:240])
                break
        if len(evidence) >= 3:
            break
    return evidence
