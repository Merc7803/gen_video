from __future__ import annotations

import json
import math
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

import httpx

from crawling_agent.storage.llm_runs import LLMRunRecord, LLMRunStore


SPEECH_KEYWORDS = {
    "speech",
    "voice",
    "tts",
    "stt",
    "text to speech",
    "speech recognition",
    "realtime audio",
    "real-time audio",
}
CONVERSATION_KEYWORDS = {
    "conversation",
    "conversational",
    "chatbot",
    "assistant",
    "dialogue",
    "realtime",
    "real-time",
    "voice assistant",
}
TIER_SCORES = {
    "official": 1.0,
    "trade_press": 0.75,
    "community_discovery": 0.45,
}
EVIDENCE_POLICY_SCORES = {
    "claim_source": 1.0,
    "verify_important_claims": 0.75,
    "discovery_only": 0.4,
}
WEIGHTS = {
    "recency": 0.25,
    "source_quality": 0.2,
    "relevance": 0.25,
    "novelty": 0.15,
    "evidence_availability": 0.15,
}
MIN_RELEVANCE_GATE_CONFIDENCE = 0.7
LLM_RELEVANCE_TOPICS = {"speech_ai", "conversational_ai"}
DEFAULT_RANKING_MODEL = "gpt-4o-mini"
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
MAX_LLM_CANDIDATE_TEXT_CHARS = 2000


class LLMRankingConfigurationError(RuntimeError):
    pass


class LLMRankingResponseError(ValueError):
    pass


class RankingClient(Protocol):
    def rank(self, *, model: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        pass


@dataclass(frozen=True)
class RankedStory:
    article_id: int
    title: str
    url: str
    source_id: str
    summary: str
    content_text: str
    published_at: str
    total_score: float
    scores: dict[str, float]
    reasons: list[str]
    claims: list[dict[str, Any]]
    rank: int | None = None
    topic: str | None = None
    confidence: float | None = None
    matched_evidence: list[str] | None = None
    best_angle: str | None = None
    risks: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "article_id": self.article_id,
            "title": self.title,
            "url": self.url,
            "source_id": self.source_id,
            "summary": self.summary,
            "content_text": self.content_text,
            "published_at": self.published_at,
            "total_score": self.total_score,
            "scores": self.scores,
            "reasons": self.reasons,
            "claims": self.claims,
        }
        if self.rank is not None:
            payload["rank"] = self.rank
        if self.topic is not None:
            payload["topic"] = self.topic
        if self.confidence is not None:
            payload["confidence"] = self.confidence
        if self.matched_evidence is not None:
            payload["matched_evidence"] = self.matched_evidence
        if self.best_angle is not None:
            payload["best_angle"] = self.best_angle
        if self.risks is not None:
            payload["risks"] = self.risks
        return payload


@dataclass(frozen=True)
class RankedStorySet:
    stories: list[RankedStory]
    input_count: int
    eligible_count: int
    filtered_out_count: int
    filter_policy: str = "strict_speech_conversation_ai"

    def __len__(self) -> int:
        return len(self.stories)

    def __iter__(self):
        return iter(self.stories)

    def __getitem__(self, index: int) -> RankedStory:
        return self.stories[index]


def score_article(article: dict[str, Any], source: dict[str, Any] | None, *, now: datetime | None = None) -> RankedStory:
    now = now or datetime.now(timezone.utc)
    source_metadata = (source or {}).get("metadata") or {}
    scores = {
        "recency": _recency_score(article, now),
        "source_quality": _source_quality_score(source_metadata),
        "relevance": _relevance_score(article),
        "novelty": 1.0,
        "evidence_availability": _evidence_availability_score(article, source_metadata),
    }
    return _ranked_story(article, scores)


def rank_articles(
    articles: list[dict[str, Any]],
    sources_by_id: dict[str, dict[str, Any]],
    *,
    top: int = 3,
    now: datetime | None = None,
) -> RankedStorySet:
    eligible_articles = [
        article
        for article in articles
        if _passes_llm_relevance_gate(article) and _claim_candidates(article)
    ]
    scored = [
        score_article(article, sources_by_id.get(str(article.get("source_id"))), now=now)
        for article in eligible_articles
    ]
    candidates = sorted(scored, key=lambda story: story.total_score, reverse=True)
    selected: list[RankedStory] = []
    for candidate in candidates:
        novelty = _novelty_score(candidate.title, [story.title for story in selected])
        scores = dict(candidate.scores)
        scores["novelty"] = novelty
        selected.append(_ranked_story(candidate.to_dict(), scores))
        selected.sort(key=lambda story: story.total_score, reverse=True)
        selected = selected[:top]
    return RankedStorySet(
        stories=selected,
        input_count=len(articles),
        eligible_count=len(eligible_articles),
        filtered_out_count=len(articles) - len(eligible_articles),
    )


def rank_articles_with_llm(
    articles: list[dict[str, Any]],
    sources_by_id: dict[str, dict[str, Any]],
    *,
    client: RankingClient,
    model: str = DEFAULT_RANKING_MODEL,
    top: int = 3,
    candidate_limit: int = 20,
    run_id: str | None = None,
    audit_store: LLMRunStore | None = None,
) -> RankedStorySet:
    eligible_articles = [
        article
        for article in articles
        if _passes_llm_relevance_gate(article) and _claim_candidates(article) and _matched_evidence(article)
    ]
    limited_articles = _limit_llm_candidates(eligible_articles, candidate_limit)
    prompt = build_llm_ranking_prompt(top=top)
    prompt_input = build_llm_ranking_payload(limited_articles, sources_by_id, top=top)
    started = time.perf_counter()
    data: dict[str, Any] | None = None
    try:
        data = client.rank(model=model, prompt=prompt, payload=prompt_input)
        ranked = _ranked_from_llm_response(
            data,
            articles=limited_articles,
            input_count=len(articles),
            eligible_count=len(eligible_articles),
            top=top,
        )
        validation = {"ok": True, "errors": []}
    except Exception as exc:
        validation = {"ok": False, "errors": [str(exc)], "error_type": type(exc).__name__}
        if audit_store and run_id:
            audit_store.record(
                LLMRunRecord(
                    run_id=run_id,
                    agent="ranking-agent",
                    item_id="top-stories",
                    model=model,
                    prompt_input=prompt_input,
                    raw_response=data or {},
                    normalized_output=None,
                    validation=validation,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                )
            )
        raise

    if audit_store and run_id:
        audit_store.record(
            LLMRunRecord(
                run_id=run_id,
                agent="ranking-agent",
                item_id="top-stories",
                model=model,
                prompt_input=prompt_input,
                raw_response=data,
                normalized_output={
                    "schema_version": "1",
                    "filter_policy": ranked.filter_policy,
                    "stories": [story.to_dict() for story in ranked.stories],
                },
                validation=validation,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        )
    return ranked


def write_ranked_stories(ranked: RankedStorySet, output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1",
        "filter_policy": ranked.filter_policy,
        "input_count": ranked.input_count,
        "eligible_count": ranked.eligible_count,
        "filtered_out_count": ranked.filtered_out_count,
        "count": len(ranked.stories),
        "stories": [story.to_dict() for story in ranked.stories],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_ranked_preview(ranked: RankedStorySet, output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Ranked Stories Preview",
        "",
        f"- Filter policy: `{ranked.filter_policy}`",
        f"- Input articles: {ranked.input_count}",
        f"- Eligible articles: {ranked.eligible_count}",
        f"- Filtered out: {ranked.filtered_out_count}",
        f"- Ranked stories: {len(ranked.stories)}",
        "",
    ]
    for story in ranked.stories:
        payload = story.to_dict()
        citation = story.claims[0]["citations"][0] if story.claims and story.claims[0].get("citations") else {}
        lines.extend(
            [
                f"## #{payload.get('rank') or len(lines)} {story.title}",
                "",
                f"- Source: `{story.source_id}`",
                f"- Score: {story.total_score}",
                f"- Topic: `{payload.get('topic', '')}`",
                f"- Confidence: {payload.get('confidence', '')}",
                f"- Reason: {story.reasons[0] if story.reasons else ''}",
                f"- Best angle: {payload.get('best_angle', '')}",
                f"- Citation: {citation.get('url', story.url)}",
                f"- Matched evidence: {'; '.join(payload.get('matched_evidence') or [])}",
                "",
            ]
        )
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def evaluate_ranking_precision(ranked_article_ids: list[int], relevant_article_ids: set[int]) -> dict[str, float | int]:
    top_one = ranked_article_ids[:1]
    top_three = ranked_article_ids[:3]
    return {
        "precision_at_1": _precision(top_one, relevant_article_ids),
        "precision_at_3": _precision(top_three, relevant_article_ids),
        "evaluated_count": len(top_three),
    }


class OpenAIRankingClient:
    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 90.0,
        max_attempts: int = 2,
        retry_delay_seconds: float = 0.5,
        progress_callback: Callable[[str], None] | None = None,
    ) -> None:
        if not api_key:
            raise LLMRankingConfigurationError("OPENAI_API_KEY is required for LLM ranking")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max(1, max_attempts)
        self.retry_delay_seconds = max(0.0, retry_delay_seconds)
        self.progress_callback = progress_callback

    def rank(self, *, model: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(1, self.max_attempts + 1):
            if self.progress_callback:
                self.progress_callback(f"OpenAI ranking request attempt {attempt}/{self.max_attempts}")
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
                return _extract_response_json(response.json())
            except (httpx.TimeoutException, httpx.HTTPStatusError) as exc:
                if attempt >= self.max_attempts or not _is_retryable_openai_error(exc):
                    raise
                if self.retry_delay_seconds:
                    time.sleep(self.retry_delay_seconds)
        raise RuntimeError("OpenAI ranking exhausted retry attempts")


def build_llm_ranking_prompt(*, top: int = 3) -> str:
    return (
        "You are the Ranking Agent for a short-form video news MVP about Speech AI and "
        "voice-focused Conversational AI. Rank only articles from the provided input. "
        f"Return the top {top} articles that are most worth turning into a 60-90 second video. "
        "Prefer articles with concrete matched_evidence about voice, speech recognition, "
        "text-to-speech, audio AI, voice agents, voice interfaces, or spoken conversation. "
        "Do not prefer generic AI, generic LLM, text-only chatbot, funding, infrastructure, "
        "or broad agent stories unless the provided evidence clearly ties them to voice/speech. "
        "Return strict JSON with exactly one key ranked_items. ranked_items must be an array "
        "of objects with article_id, rank, video_worthiness_score, topic_fit_score, "
        "newsworthiness_score, evidence_score, freshness_score, reason, best_angle, and risks. "
        "All score fields must be numbers from 0 to 1. risks must be an array of strings."
    )


def build_llm_ranking_payload(
    articles: list[dict[str, Any]],
    sources_by_id: dict[str, dict[str, Any]],
    *,
    top: int = 3,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "task": "rank_top_video_stories",
        "top": top,
        "candidates": [_llm_candidate_payload(article, sources_by_id.get(str(article.get("source_id")))) for article in articles],
    }


def _ranked_story(article: dict[str, Any], scores: dict[str, float]) -> RankedStory:
    rounded_scores = {key: round(value, 4) for key, value in scores.items()}
    total = sum(rounded_scores[key] * WEIGHTS[key] for key in WEIGHTS)
    return RankedStory(
        article_id=int(article.get("article_id") or article["id"]),
        title=str(article["title"]),
        url=str(article["url"]),
        source_id=str(article["source_id"]),
        summary=str(article.get("summary") or ""),
        content_text=str(article.get("content_text") or ""),
        published_at=str(article.get("published_at") or ""),
        total_score=round(total * 100, 2),
        scores=rounded_scores,
        reasons=_reasons(rounded_scores),
        claims=_claim_candidates(article),
    )


def _ranked_from_llm_response(
    data: dict[str, Any],
    *,
    articles: list[dict[str, Any]],
    input_count: int,
    eligible_count: int,
    top: int,
) -> RankedStorySet:
    if not isinstance(data, dict):
        raise LLMRankingResponseError("LLM ranking response must be an object")
    items = data.get("ranked_items")
    if not isinstance(items, list):
        raise LLMRankingResponseError("LLM ranking response must include ranked_items array")

    article_by_id = {int(article.get("article_id") or article["id"]): article for article in articles}
    selected: list[RankedStory] = []
    seen: set[int] = set()
    for fallback_rank, item in enumerate(items[:top], start=1):
        if not isinstance(item, dict):
            raise LLMRankingResponseError("ranked_items entries must be objects")
        article_id = _parse_article_id(item.get("article_id"))
        if article_id not in article_by_id:
            raise LLMRankingResponseError(f"article_id {article_id} is not present in ranking input")
        if article_id in seen:
            raise LLMRankingResponseError(f"article_id {article_id} is duplicated in ranking output")
        seen.add(article_id)
        article = article_by_id[article_id]
        claims = _claim_candidates(article)
        evidence = _matched_evidence(article)
        if not claims:
            raise LLMRankingResponseError(f"article_id {article_id} has no citations")
        if not evidence:
            raise LLMRankingResponseError(f"article_id {article_id} has no matched_evidence")
        scores = {
            "video_worthiness": _parse_unit_score(item.get("video_worthiness_score"), "video_worthiness_score"),
            "topic_fit": _parse_unit_score(item.get("topic_fit_score"), "topic_fit_score"),
            "newsworthiness": _parse_unit_score(item.get("newsworthiness_score"), "newsworthiness_score"),
            "evidence": _parse_unit_score(item.get("evidence_score"), "evidence_score"),
            "freshness": _parse_unit_score(item.get("freshness_score"), "freshness_score"),
        }
        decision = _relevance_decision(article) or {}
        selected.append(
            RankedStory(
                article_id=article_id,
                title=str(article["title"]),
                url=str(article["url"]),
                source_id=str(article["source_id"]),
                summary=str(article.get("summary") or ""),
                content_text=str(article.get("content_text") or ""),
                published_at=str(article.get("published_at") or ""),
                total_score=round(scores["video_worthiness"] * 100, 2),
                scores=scores,
                reasons=[_required_string(item.get("reason"), "reason")],
                claims=claims,
                rank=_parse_rank(item.get("rank"), fallback_rank),
                topic=str(decision.get("topic_scope") or decision.get("topic") or ""),
                confidence=_decision_confidence(decision),
                matched_evidence=evidence,
                best_angle=_required_string(item.get("best_angle"), "best_angle"),
                risks=_string_list(item.get("risks"), "risks"),
            )
        )

    selected.sort(key=lambda story: story.rank or 999)
    return RankedStorySet(
        stories=selected,
        input_count=input_count,
        eligible_count=eligible_count,
        filtered_out_count=input_count - eligible_count,
        filter_policy="llm_first_speech_conversation_ai",
    )


def _claim_candidates(article: dict[str, Any]) -> list[dict[str, Any]]:
    existing_claims = article.get("claims")
    if isinstance(existing_claims, list) and _all_claims_have_citations(existing_claims):
        return existing_claims

    citation = _citation(article)
    if citation is None:
        return []

    claim_texts = [
        str(article.get("title") or "").strip(),
        str(article.get("summary") or "").strip(),
    ]
    claims: list[dict[str, Any]] = []
    seen: set[str] = set()
    for claim_text in claim_texts:
        if not claim_text or claim_text.lower() in seen:
            continue
        seen.add(claim_text.lower())
        claims.append(
            {
                "claim_id": f"claim_{len(claims) + 1}",
                "text": claim_text,
                "citations": [citation],
            }
        )
    return claims


def _citation(article: dict[str, Any]) -> dict[str, str] | None:
    url = str(article.get("url") or "").strip()
    source_id = str(article.get("source_id") or "").strip()
    title = str(article.get("title") or "").strip()
    if not url or not source_id or not title:
        return None

    citation = {
        "url": url,
        "source_id": source_id,
        "title": title,
    }
    published_at = str(article.get("published_at") or "").strip()
    if published_at:
        citation["published_at"] = published_at
    return citation


def _llm_candidate_payload(article: dict[str, Any], source: dict[str, Any] | None) -> dict[str, Any]:
    decision = _relevance_decision(article) or {}
    return {
        "article_id": int(article.get("article_id") or article["id"]),
        "title": str(article.get("title") or ""),
        "summary": str(article.get("summary") or ""),
        "content_text": _clip(str(article.get("content_text") or ""), MAX_LLM_CANDIDATE_TEXT_CHARS),
        "source_id": str(article.get("source_id") or ""),
        "source_name": str((source or {}).get("name") or ""),
        "published_at": str(article.get("published_at") or ""),
        "url": str(article.get("url") or ""),
        "topic": str(decision.get("topic") or ""),
        "topic_scope": str(decision.get("topic_scope") or ""),
        "confidence": _decision_confidence(decision),
        "reason": str(decision.get("reason") or ""),
        "matched_evidence": _matched_evidence(article),
        "citations": [_citation(article)] if _citation(article) else [],
        "claims": _claim_candidates(article),
    }


def _limit_llm_candidates(articles: list[dict[str, Any]], candidate_limit: int) -> list[dict[str, Any]]:
    limit = max(1, candidate_limit)
    return sorted(articles, key=_candidate_sort_timestamp, reverse=True)[:limit]


def _candidate_sort_timestamp(article: dict[str, Any]) -> str:
    return str(article.get("published_at") or article.get("discovered_at") or "")


def _matched_evidence(article: dict[str, Any]) -> list[str]:
    decision = _relevance_decision(article) or {}
    evidence = decision.get("matched_evidence")
    if not isinstance(evidence, list):
        return []
    return [str(item).strip() for item in evidence if str(item).strip()]


def _parse_article_id(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise LLMRankingResponseError("article_id must be an integer")
    return value


def _parse_rank(value: Any, fallback: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return fallback
    return value


def _parse_unit_score(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise LLMRankingResponseError(f"{field_name} must be a number from 0 to 1")
    score = float(value)
    if score < 0.0 or score > 1.0:
        raise LLMRankingResponseError(f"{field_name} must be a number from 0 to 1")
    return round(score, 4)


def _required_string(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise LLMRankingResponseError(f"{field_name} is required")
    return text


def _string_list(value: Any, field_name: str) -> list[str]:
    if not isinstance(value, list):
        raise LLMRankingResponseError(f"{field_name} must be an array")
    return [str(item).strip() for item in value if str(item).strip()]


def _clip(value: str, max_chars: int) -> str:
    text = value.strip()
    return text if len(text) <= max_chars else text[: max_chars - 1].rstrip() + "…"


def _precision(predicted_ids: list[int], relevant_ids: set[int]) -> float:
    if not predicted_ids:
        return 0.0
    return sum(1 for article_id in predicted_ids if article_id in relevant_ids) / len(predicted_ids)


def _extract_response_json(response_payload: dict[str, Any]) -> dict[str, Any]:
    for item in response_payload.get("output", []):
        for content in item.get("content", []):
            text = content.get("text")
            if isinstance(text, str) and text.strip():
                parsed = json.loads(text)
                if not isinstance(parsed, dict):
                    raise LLMRankingResponseError("OpenAI ranking response text must decode to a JSON object")
                return parsed
    output_text = response_payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        parsed = json.loads(output_text)
        if not isinstance(parsed, dict):
            raise LLMRankingResponseError("OpenAI ranking response text must decode to a JSON object")
        return parsed
    raise LLMRankingResponseError("OpenAI ranking response did not include JSON text")


def _is_retryable_openai_error(exc: Exception) -> bool:
    if isinstance(exc, httpx.TimeoutException):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in {429, 500, 502, 503, 504}
    return False


def _all_claims_have_citations(claims: list[Any]) -> bool:
    for claim in claims:
        if not isinstance(claim, dict):
            return False
        citations = claim.get("citations")
        if not isinstance(citations, list) or not citations:
            return False
        if any(not isinstance(citation, dict) or not citation.get("url") for citation in citations):
            return False
    return True


def _recency_score(article: dict[str, Any], now: datetime) -> float:
    timestamp = _parse_datetime(article.get("published_at") or article.get("discovered_at"))
    if timestamp is None:
        return 0.25
    age_hours = max((now - timestamp).total_seconds() / 3600, 0)
    return max(0.0, math.exp(-age_hours / 72))


def _source_quality_score(metadata: dict[str, Any]) -> float:
    return TIER_SCORES.get(str(metadata.get("tier") or ""), 0.5)


def _evidence_availability_score(article: dict[str, Any], metadata: dict[str, Any]) -> float:
    base = EVIDENCE_POLICY_SCORES.get(str(metadata.get("evidence_policy") or ""), 0.5)
    if article.get("content_text"):
        return min(1.0, base + 0.15)
    if article.get("summary"):
        return min(0.85, base)
    return max(0.2, base - 0.25)


def _relevance_score(article: dict[str, Any]) -> float:
    decision = _relevance_decision(article)
    text = _article_text(article)
    speech_hits = sum(1 for keyword in SPEECH_KEYWORDS if keyword in text)
    conversation_hits = sum(1 for keyword in CONVERSATION_KEYWORDS if keyword in text)
    keyword_score = min(1.0, (speech_hits * 0.22) + (conversation_hits * 0.18))
    llm_score = _decision_confidence(decision)
    if decision and decision.get("topic") in LLM_RELEVANCE_TOPICS:
        llm_score = min(1.0, llm_score + 0.05)
    score = max(keyword_score, llm_score)
    return score if score > 0 else 0.1


def is_speech_conversation_relevant(article: dict[str, Any]) -> bool:
    return _passes_llm_relevance_gate(article)


def _passes_llm_relevance_gate(article: dict[str, Any]) -> bool:
    decision = _relevance_decision(article)
    if not decision:
        return False
    return (
        decision.get("is_relevant") is True
        and decision.get("topic") in LLM_RELEVANCE_TOPICS
        and _decision_confidence(decision) >= MIN_RELEVANCE_GATE_CONFIDENCE
    )


def _relevance_decision(article: dict[str, Any]) -> dict[str, Any] | None:
    raw_metadata = article.get("raw_metadata")
    if not isinstance(raw_metadata, dict):
        return None
    decision = raw_metadata.get("relevance_decision")
    return decision if isinstance(decision, dict) else None


def _decision_confidence(decision: dict[str, Any] | None) -> float:
    if not decision:
        return 0.0
    value = decision.get("confidence")
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0.0
    return max(0.0, min(1.0, float(value)))


def _article_text(article: dict[str, Any]) -> str:
    return " ".join(
        str(article.get(key) or "")
        for key in ("title", "summary", "content_text")
    ).lower()


def _novelty_score(title: str, selected_titles: list[str]) -> float:
    if not selected_titles:
        return 1.0
    title_tokens = _tokens(title)
    if not title_tokens:
        return 0.8
    max_similarity = max(_jaccard(title_tokens, _tokens(selected)) for selected in selected_titles)
    return max(0.25, 1.0 - max_similarity)


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _tokens(value: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", value.lower()) if len(token) > 2}


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _reasons(scores: dict[str, float]) -> list[str]:
    reasons: list[str] = []
    if scores["relevance"] >= 0.5:
        reasons.append("matches speech/conversational AI keywords")
    if scores["source_quality"] >= 0.75:
        reasons.append("comes from a trusted source tier")
    if scores["evidence_availability"] >= 0.75:
        reasons.append("has stronger citation/evidence availability")
    if scores["recency"] >= 0.7:
        reasons.append("recent enough for a daily Shorts roundup")
    return reasons or ["ranked by baseline MVP scoring"]
