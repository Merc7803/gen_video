from __future__ import annotations

import logging
import time
import uuid
import inspect
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Callable, Iterator, Protocol

from crawling_agent.config import Settings, load_sources
from crawling_agent.domain import ArticleCandidate, CrawlStep, Source
from crawling_agent.extraction import ArticleLLMPayload
from crawling_agent.extraction.article import ExtractedArticle, extract_article_html, normalize_extraction_output
from crawling_agent.ingestion import GDELTAdapter, RateLimitError, RSSAdapter, RawPayloadContext, SourceAdapter, SourceFetchError
from crawling_agent.ingestion.crawl_window import INITIAL_CRAWL_WINDOW_DAYS, apply_crawl_window, commit_crawl_window_cursor
from crawling_agent.ingestion.fetch import FetchPolicy, WebFetchResponse, WebFetcher
from crawling_agent.relevance import (
    ArticleRelevanceDecision,
    KeywordRelevanceFilterAgent,
    RelevanceFilterAgent,
    RelevanceFilterConfig,
)
from crawling_agent.storage import LLMRunStore, LocalObjectStore, Repository, connect, initialize_database

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CrawlResult:
    run_id: str
    status: str
    total_candidates: int
    inserted_count: int
    duplicate_count: int
    error_count: int


class RelevanceGate(Protocol):
    def classify(self, payload: ArticleLLMPayload) -> ArticleRelevanceDecision:
        pass


class ArticleFetcher(Protocol):
    def fetch(self, url: str) -> WebFetchResponse:
        pass


class CrawlRunner:
    def __init__(
        self,
        settings: Settings,
        show_progress: bool = False,
        relevance_filter_agent: RelevanceGate | None = None,
        article_fetcher: ArticleFetcher | None = None,
        article_extractor: Callable[..., ExtractedArticle] = extract_article_html,
        source_filter: str | None = None,
        crawl_window_days: int = INITIAL_CRAWL_WINDOW_DAYS,
        use_source_cursor: bool = True,
        commit_source_cursor: bool = True,
    ) -> None:
        self.settings = settings
        self.show_progress = show_progress
        self.source_filter = source_filter
        self.crawl_window_days = crawl_window_days
        self.use_source_cursor = use_source_cursor
        self.commit_source_cursor = commit_source_cursor
        self.adapters: dict[str, SourceAdapter] = {
            "rss": RSSAdapter(settings.http_timeout_seconds, settings.http_user_agent),
            "gdelt": GDELTAdapter(settings.http_timeout_seconds, settings.http_user_agent),
        }
        self.article_fetcher = article_fetcher or WebFetcher(
            policy=FetchPolicy(
                timeout_seconds=settings.http_timeout_seconds,
                user_agent=settings.http_user_agent,
            )
        )
        self.article_extractor = article_extractor
        self.object_store = LocalObjectStore(settings.raw_payload_store_path)
        self.llm_run_store = LLMRunStore()
        relevance_config_values = {
            "openai_api_key": settings.openai_api_key,
            "model": settings.relevance_filter_model,
            "confidence_threshold": settings.relevance_filter_confidence_threshold,
            "mode": settings.relevance_filter_mode,
        }
        if relevance_filter_agent is not None:
            self.relevance_filter_agent = relevance_filter_agent
        elif settings.relevance_filter_mode == "keyword":
            self.relevance_filter_agent = KeywordRelevanceFilterAgent()
        else:
            self.relevance_filter_agent = RelevanceFilterAgent(config=RelevanceFilterConfig(**relevance_config_values))

    def run_once(self) -> CrawlResult:
        self._progress("Initializing database")
        initialize_database(self.settings.database_path)
        self._progress(f"Loading sources from {self.settings.sources_path}")
        sources = [source for source in load_sources(self.settings.sources_path) if source.enabled]
        if self.source_filter:
            sources = [source for source in sources if source.id == self.source_filter]
            if not sources:
                raise ValueError(f"enabled source not found for backfill: {self.source_filter}")
        run_id = str(uuid.uuid4())
        total_candidates = 0
        inserted_count = 0
        duplicate_count = 0
        error_count = 0

        self._progress(f"Starting crawl run {run_id} with {len(sources)} enabled sources")
        with connect(self.settings.database_path) as connection:
            repository = Repository(connection)
            repository.upsert_sources(sources)
            repository.create_run(run_id, len(sources))
            repository.log("INFO", logger.name, "crawl run started", run_id=run_id, event="crawl_started")

            for index, source in enumerate(sources, start=1):
                self._progress(f"[{index}/{len(sources)}] Fetching {source.id} ({source.type})")
                try:
                    candidates = self._fetch_source(repository, run_id, source)
                    total_candidates += len(candidates)
                    inserted, duplicates = self._store_candidates(repository, run_id, source, candidates)
                    inserted_count += inserted
                    duplicate_count += duplicates
                    self._progress(
                        f"[{index}/{len(sources)}] Stored {source.id}: candidates={len(candidates)}, inserted={inserted}, duplicates={duplicates}"
                    )
                except (RateLimitError, SourceFetchError) as exc:
                    error_count += 1
                    self._progress(f"[{index}/{len(sources)}] Source warning {source.id}: {exc}")
                    repository.record_step(
                        CrawlStep(run_id=run_id, source_id=source.id, step="source", status="failed", error=str(exc))
                    )
                    repository.log(
                        "WARNING",
                        logger.name,
                        str(exc),
                        run_id=run_id,
                        source_id=source.id,
                        step="source",
                        event="source_fetch_failed",
                    )
                    logger.warning(
                        str(exc),
                        extra={"run_id": run_id, "source_id": source.id, "step": "source", "event": "source_fetch_failed"},
                    )
                except Exception as exc:
                    error_count += 1
                    self._progress(f"[{index}/{len(sources)}] Source error {source.id}: {exc}")
                    repository.record_step(
                        CrawlStep(run_id=run_id, source_id=source.id, step="source", status="failed", error=str(exc))
                    )
                    repository.log(
                        "ERROR",
                        logger.name,
                        f"source failed: {exc}",
                        run_id=run_id,
                        source_id=source.id,
                        step="source",
                        event="source_failed",
                    )
                    logger.exception("source failed", extra={"run_id": run_id, "source_id": source.id, "step": "source"})

            status = "failed" if error_count == len(sources) and sources else "partial_success" if error_count else "success"
            repository.finish_run(run_id, status, total_candidates, inserted_count, duplicate_count, error_count)
            repository.log("INFO", logger.name, "crawl run finished", run_id=run_id, event="crawl_finished")

        result = CrawlResult(run_id, status, total_candidates, inserted_count, duplicate_count, error_count)
        self._progress(
            f"Finished run {run_id}: status={status}, candidates={total_candidates}, inserted={inserted_count}, duplicates={duplicate_count}, errors={error_count}"
        )
        return result

    def run_forever(self) -> None:
        while True:
            result = self.run_once()
            self._progress(f"Next crawl starts in {self.settings.crawl_interval_seconds} seconds; last_run={result.run_id}")
            time.sleep(self.settings.crawl_interval_seconds)

    def _fetch_source(self, repository: Repository, run_id: str, source: Source) -> list[ArticleCandidate]:
        adapter = self.adapters[source.type]
        context = RawPayloadContext(
            run_id=run_id,
            record=lambda **kwargs: self._record_raw_payload(repository, run_id=run_id, **kwargs),
        )
        with _timer() as elapsed:
            candidates = adapter.fetch(source, context)
        repository.record_step(
            CrawlStep(
                run_id=run_id,
                source_id=source.id,
                step="fetch_normalize",
                status="success",
                input_count=1,
                output_count=len(candidates),
                duration_ms=elapsed(),
                message=f"Fetched {len(candidates)} candidates",
            )
        )
        repository.log(
            "INFO",
            logger.name,
            f"fetched {len(candidates)} candidates",
            run_id=run_id,
            source_id=source.id,
            step="fetch_normalize",
            event="source_fetched",
            extra={"candidate_count": len(candidates)},
        )
        return candidates

    def _record_raw_payload(
        self,
        repository: Repository,
        *,
        run_id: str,
        source_id: str,
        payload_type: str,
        url: str,
        body: bytes,
        content_type: str,
    ) -> str:
        stored = self.object_store.put(
            body,
            source_id=source_id,
            payload_type=payload_type,
            run_id=run_id,
            content_type=content_type,
            url=url,
        )
        repository.insert_raw_payload(
            run_id=run_id,
            source_id=source_id,
            payload_type=payload_type,
            url=url,
            object_key=stored.object_key,
            content_type=stored.content_type,
            sha256=stored.sha256,
            byte_size=stored.byte_size,
            storage_backend=stored.storage_backend,
        )
        return stored.object_key

    def _store_candidates(self, repository: Repository, run_id: str, source: Source, candidates: list[ArticleCandidate]) -> tuple[int, int]:
        inserted = 0
        duplicates = 0
        rejected = 0
        sent_to_llm = 0
        accepted_by_llm = 0
        reject_reasons: Counter[str] = Counter()
        window = apply_crawl_window(
            repository,
            source,
            candidates,
            initial_window_days=self.crawl_window_days,
            use_cursor=self.use_source_cursor,
        )
        with _timer() as elapsed:
            for candidate in window.candidates:
                try:
                    candidate = self._extract_candidate_for_relevance(repository, run_id, candidate)
                except Exception as exc:
                    rejected += 1
                    _log_relevance_rejection(repository, run_id, source, candidate, _extraction_rejection(candidate, exc))
                    continue
                try:
                    sent_to_llm += 1
                    decision = self._classify_relevance(repository, run_id, candidate)
                except Exception as exc:
                    rejected += 1
                    decision = _llm_rejection(candidate, exc)
                    reject_reasons[decision.reject_reason or "unknown"] += 1
                    _log_relevance_rejection(repository, run_id, source, candidate, decision)
                    continue
                if not decision.passes_threshold(self.settings.relevance_filter_confidence_threshold):
                    rejected += 1
                    reject_reasons[decision.reject_reason or "below_relevance_threshold"] += 1
                    _log_relevance_rejection(repository, run_id, source, candidate, decision)
                    continue
                accepted_by_llm += 1
                was_inserted, _article_id = repository.insert_article(candidate)
                if was_inserted:
                    inserted += 1
                    if _article_id is not None:
                        decision_with_article_id = ArticleRelevanceDecision(
                            article_id=_article_id,
                            is_relevant=decision.is_relevant,
                            topic=decision.topic,
                            confidence=decision.confidence,
                            reason=decision.reason,
                            reject_reason=decision.reject_reason,
                            topic_scope=decision.topic_scope,
                            relevance_level=decision.relevance_level,
                            matched_evidence=decision.matched_evidence,
                        )
                        repository.save_article_relevance_decision(_article_id, decision_with_article_id.to_dict())
                else:
                    duplicates += 1
        if self.commit_source_cursor:
            commit_crawl_window_cursor(repository, source, window)
        _log_relevance_source_metrics(
            repository,
            run_id,
            source,
            sent_to_llm=sent_to_llm,
            accepted=accepted_by_llm,
            rejected=rejected,
            reject_reasons=reject_reasons,
        )
        repository.record_step(
            CrawlStep(
                run_id=run_id,
                source_id=source.id,
                step="dedupe_store",
                status="success",
                input_count=len(candidates),
                output_count=inserted,
                duration_ms=elapsed(),
                message=(
                    f"Inserted {inserted}, duplicated {duplicates}, "
                    f"skipped_initial_window {window.skipped_initial_window}, "
                    f"skipped_before_cursor {window.skipped_before_cursor}, "
                    f"skipped_missing_timestamp {window.skipped_missing_timestamp}, "
                    f"llm_accepted {inserted + duplicates}, llm_rejected {rejected}"
                ),
            )
        )
        return inserted, duplicates

    def _progress(self, message: str) -> None:
        if self.show_progress:
            print(f"[worker] {message}", flush=True)

    def _extract_candidate_for_relevance(
        self,
        repository: Repository,
        run_id: str,
        candidate: ArticleCandidate,
    ) -> ArticleCandidate:
        response = self.article_fetcher.fetch(candidate.url)
        raw_payload_ref = self._record_raw_payload(
            repository,
            run_id=run_id,
            source_id=candidate.source_id,
            payload_type="article_html",
            url=response.url,
            body=response.body,
            content_type="text/html",
        )
        extracted: ExtractedArticle | None = None
        extraction_error: Exception | None = None
        try:
            extracted = self.article_extractor(response.body, url=response.url)
        except Exception as exc:
            extraction_error = exc
        output = normalize_extraction_output(
            title=candidate.title,
            summary=candidate.summary,
            content_text=candidate.content_text,
            published_at=candidate.published_at,
            url=candidate.url,
            source_id=candidate.source_id,
            raw_payload_ref=raw_payload_ref,
            raw_metadata=dict(candidate.raw_metadata if isinstance(candidate.raw_metadata, dict) else {}),
            extracted=extracted,
            extraction_error=extraction_error,
        )
        return replace(
            candidate,
            title=output.title,
            content_text=output.content_text,
            summary=output.summary,
            language=(extracted.language if extracted else None) or candidate.language,
            raw_metadata=output.raw_metadata,
        )

    def _classify_relevance(
        self,
        repository: Repository,
        run_id: str,
        candidate: ArticleCandidate,
    ) -> ArticleRelevanceDecision:
        payload = _candidate_relevance_payload(candidate)
        classify = self.relevance_filter_agent.classify
        parameters = inspect.signature(classify).parameters
        if {"run_id", "item_id", "audit_store"}.issubset(parameters):
            audit_store = LLMRunStore(
                self.llm_run_store.root_path,
                manifest_writer=lambda artifact_path, record: repository.insert_llm_run(
                    run_id=record.run_id,
                    agent=record.agent,
                    item_id=record.item_id,
                    model=record.model,
                    artifact_path=str(artifact_path),
                    validation_ok=record.validation.get("ok") is True,
                    validation_errors=list(record.validation.get("errors") or []),
                    latency_ms=record.latency_ms,
                    input_tokens=_int_or_none(record.usage.get("input_tokens")),
                    output_tokens=_int_or_none(record.usage.get("output_tokens")),
                    total_tokens=_int_or_none(record.usage.get("total_tokens")),
                    cost_estimate_usd=record.cost_estimate_usd,
                    created_at=record.created_at,
                ),
            )
            return classify(
                payload,
                run_id=run_id,
                item_id=candidate.content_hash,
                audit_store=audit_store,
            )
        return classify(payload)


@contextmanager
def _timer() -> Iterator[Callable[[], int]]:
    started = time.perf_counter()

    def elapsed_ms() -> int:
        return int((time.perf_counter() - started) * 1000)

    yield elapsed_ms


def _candidate_relevance_payload(candidate: ArticleCandidate) -> ArticleLLMPayload:
    return ArticleLLMPayload(
        article_id=0,
        title=candidate.title,
        summary=candidate.summary,
        source_id=candidate.source_id,
        url=candidate.url,
        canonical_url=candidate.canonical_url,
        published_at=candidate.published_at.isoformat() if candidate.published_at else None,
        content_text=(candidate.content_text or candidate.summary or candidate.title).strip(),
        metadata={"content_hash": candidate.content_hash},
        raw_payload_ref=_raw_payload_ref(candidate),
    )


def _int_or_none(value: object) -> int | None:
    return int(value) if isinstance(value, int | float) else None


def _raw_payload_ref(candidate: ArticleCandidate) -> str | None:
    raw_metadata = candidate.raw_metadata if isinstance(candidate.raw_metadata, dict) else {}
    value = raw_metadata.get("raw_payload_ref")
    return str(value).strip() if value else None


def _extraction_rejection(candidate: ArticleCandidate, exc: Exception) -> ArticleRelevanceDecision:
    del candidate
    return ArticleRelevanceDecision(
        article_id=0,
        is_relevant=False,
        topic=None,
        confidence=0.0,
        reason=f"Article extraction failed before LLM relevance review: {exc}",
        reject_reason="extraction_failed",
        topic_scope="out_of_scope",
        relevance_level="out_of_scope",
        matched_evidence=[],
    )


def _llm_rejection(candidate: ArticleCandidate, exc: Exception) -> ArticleRelevanceDecision:
    del candidate
    return ArticleRelevanceDecision(
        article_id=0,
        is_relevant=False,
        topic=None,
        confidence=0.0,
        reason=f"LLM relevance classification failed after retry: {exc}",
        reject_reason="llm_classification_failed",
        topic_scope="out_of_scope",
        relevance_level="out_of_scope",
        matched_evidence=[],
    )


def _log_relevance_rejection(
    repository: Repository,
    run_id: str,
    source: Source,
    candidate: ArticleCandidate,
    decision: ArticleRelevanceDecision,
) -> None:
    repository.log(
        "INFO",
        logger.name,
        "candidate rejected by LLM relevance gate",
        run_id=run_id,
        source_id=source.id,
        step="relevance_filter",
        event="relevance_rejected",
        extra={
            "candidate": {
                "title": candidate.title,
                "url": candidate.url,
                "source_id": candidate.source_id,
                "published_at": candidate.published_at.isoformat() if candidate.published_at else None,
            },
            "relevance_decision": decision.to_dict(),
        },
    )


def _log_relevance_source_metrics(
    repository: Repository,
    run_id: str,
    source: Source,
    *,
    sent_to_llm: int,
    accepted: int,
    rejected: int,
    reject_reasons: Counter[str],
) -> None:
    acceptance_rate = round(accepted / sent_to_llm, 4) if sent_to_llm else 0.0
    metrics = {
        "source_id": source.id,
        "sent_to_llm": sent_to_llm,
        "accepted": accepted,
        "rejected": rejected,
        "acceptance_rate": acceptance_rate,
        "top_reject_reasons": dict(reject_reasons.most_common(5)),
    }
    repository.log(
        "INFO",
        logger.name,
        "relevance metrics by source",
        run_id=run_id,
        source_id=source.id,
        step="relevance_filter",
        event="relevance_source_metrics",
        extra={"metrics": metrics},
    )
