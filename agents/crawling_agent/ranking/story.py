from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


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

    def to_dict(self) -> dict[str, Any]:
        return {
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
