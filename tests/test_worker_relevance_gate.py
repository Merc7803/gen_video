from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from crawling_agent.config import Settings
from crawling_agent.domain import ArticleCandidate, Source, utc_now
from crawling_agent.extraction import canonicalize_url, content_hash
from crawling_agent.extraction.article import ExtractedArticle
from crawling_agent.extraction.llm_payload import ArticleLLMPayload
from crawling_agent.ingestion.fetch import WebFetchResponse
from crawling_agent.relevance import ArticleRelevanceDecision
from crawling_agent.storage import LLMRunRecord, Repository, connect, initialize_database
from crawling_agent.worker.runner import CrawlRunner


TEST_OPENAI_KEY = "test-" + "key"


class FakeRelevanceFilterAgent:
    def __init__(self, accepted_title: str) -> None:
        self.accepted_title = accepted_title
        self.payloads: list[ArticleLLMPayload] = []

    def classify(self, payload: ArticleLLMPayload) -> ArticleRelevanceDecision:
        self.payloads.append(payload)
        is_relevant = payload.title == self.accepted_title
        return ArticleRelevanceDecision(
            article_id=payload.article_id,
            is_relevant=is_relevant,
            topic="speech_ai" if is_relevant else None,
            topic_scope="speech_ai" if is_relevant else "out_of_scope",
            relevance_level="primary_relevant" if is_relevant else "out_of_scope",
            confidence=0.93 if is_relevant else 0.12,
            matched_evidence=["Speech AI systems are improving response latency."] if is_relevant else [],
            reason="Matches Speech AI scope." if is_relevant else "Generic AI story.",
            reject_reason=None if is_relevant else "Not mainly Speech AI or Conversational AI.",
        )


class FixedDecisionRelevanceFilterAgent:
    def __init__(self, decisions: dict[str, ArticleRelevanceDecision]) -> None:
        self.decisions = decisions
        self.payloads: list[ArticleLLMPayload] = []

    def classify(self, payload: ArticleLLMPayload) -> ArticleRelevanceDecision:
        self.payloads.append(payload)
        return self.decisions[payload.title]


class FailingOnceRelevanceFilterAgent:
    def __init__(self, failing_title: str, accepted_title: str) -> None:
        self.failing_title = failing_title
        self.accepted_title = accepted_title
        self.payloads: list[ArticleLLMPayload] = []

    def classify(self, payload: ArticleLLMPayload) -> ArticleRelevanceDecision:
        self.payloads.append(payload)
        if payload.title == self.failing_title:
            raise RuntimeError("OpenAI returned 503 Service Unavailable")
        is_relevant = payload.title == self.accepted_title
        return ArticleRelevanceDecision(
            article_id=payload.article_id,
            is_relevant=is_relevant,
            topic="speech_ai" if is_relevant else None,
            topic_scope="speech_ai" if is_relevant else "out_of_scope",
            relevance_level="primary_relevant" if is_relevant else "out_of_scope",
            confidence=0.92 if is_relevant else 0.1,
            matched_evidence=["Speech AI systems are improving response latency."] if is_relevant else [],
            reason="Matches Speech AI scope." if is_relevant else "Out of scope.",
            reject_reason=None if is_relevant else "out_of_scope",
        )


class AuditAwareRelevanceFilterAgent:
    def __init__(self) -> None:
        self.audit_contexts: list[dict[str, object]] = []

    def classify(
        self,
        payload: ArticleLLMPayload,
        *,
        run_id: str | None = None,
        item_id: str | None = None,
        audit_store: object | None = None,
    ) -> ArticleRelevanceDecision:
        self.audit_contexts.append({"run_id": run_id, "item_id": item_id, "audit_store": audit_store})
        if audit_store is not None and run_id is not None:
            audit_store.record(
                LLMRunRecord(
                    run_id=run_id,
                    agent="relevance_filter",
                    item_id=item_id or "article",
                    model="gpt-test",
                    prompt_input=payload.to_dict(),
                    raw_response={"decision": "accept"},
                    normalized_output={"decision": "accept"},
                    validation={"ok": True, "errors": []},
                    latency_ms=12,
                )
            )
        return ArticleRelevanceDecision(
            article_id=payload.article_id,
            is_relevant=True,
            topic="speech_ai",
            topic_scope="speech_ai",
            relevance_level="primary_relevant",
            confidence=0.92,
            matched_evidence=["Speech AI systems are improving response latency."],
            reason="Matches Speech AI scope.",
            reject_reason=None,
        )


class FakeArticleFetcher:
    def __init__(self, responses: dict[str, bytes]) -> None:
        self.responses = responses
        self.urls: list[str] = []

    def fetch(self, url: str) -> WebFetchResponse:
        self.urls.append(url)
        if url not in self.responses:
            raise OSError(f"missing fake response for {url}")
        return WebFetchResponse(status=200, body=self.responses[url], url=url)


class FakeArticleExtractor:
    def __init__(self, extracted: dict[str, ExtractedArticle], failures: set[str] | None = None) -> None:
        self.extracted = extracted
        self.failures = failures or set()
        self.urls: list[str] = []

    def __call__(self, body: bytes, *, url: str) -> ExtractedArticle:
        del body
        self.urls.append(url)
        if url in self.failures:
            raise ValueError("Trafilatura could not extract article text")
        return self.extracted[url]


def candidate(title: str, url: str, summary: str) -> ArticleCandidate:
    published_at = utc_now()
    return ArticleCandidate(
        title=title,
        url=url,
        canonical_url=canonicalize_url(url),
        content_hash=content_hash(title, published_at, "src"),
        source_id="src",
        published_at=published_at,
        discovered_at=utc_now(),
        summary=summary,
        content_text=summary,
    )


class WorkerRelevanceGateTests(unittest.TestCase):
    def test_store_candidates_inserts_only_llm_accepted_articles_and_logs_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            settings = Settings(database_path=db_path, **{"openai_api_key": TEST_OPENAI_KEY})
            relevance_agent = FakeRelevanceFilterAgent("Speech AI latency update")
            fetcher = FakeArticleFetcher(
                {
                    "https://example.com/speech": b"<html>speech</html>",
                    "https://example.com/cloud": b"<html>cloud</html>",
                }
            )
            extractor = FakeArticleExtractor(
                {
                    "https://example.com/speech": ExtractedArticle(
                        text="Speech AI systems are improving response latency.",
                        summary="Speech AI systems are improving response latency.",
                        language="en",
                        metadata={},
                    ),
                    "https://example.com/cloud": ExtractedArticle(
                        text="A generic enterprise cloud funding article.",
                        summary="A generic enterprise cloud funding article.",
                        language="en",
                        metadata={},
                    ),
                }
            )
            runner = CrawlRunner(
                settings,
                relevance_filter_agent=relevance_agent,
                article_fetcher=fetcher,
                article_extractor=extractor,
            )
            source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")
            accepted = candidate(
                "Speech AI latency update",
                "https://example.com/speech",
                "Speech AI systems are improving response latency.",
            )
            rejected = candidate(
                "Generic cloud funding",
                "https://example.com/cloud",
                "A generic enterprise cloud funding article.",
            )

            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([source])
                repo.create_run("run1", 1)

                inserted, duplicates = runner._store_candidates(repo, "run1", source, [accepted, rejected])

                articles = repo.list_articles()
                rejected_logs = connection.execute(
                    """
                    SELECT event, extra_json
                    FROM app_logs
                    WHERE event = 'relevance_rejected'
                    """
                ).fetchall()

        self.assertEqual(1, inserted)
        self.assertEqual(0, duplicates)
        self.assertEqual(["Speech AI latency update"], [article["title"] for article in articles])
        decision = articles[0]["raw_metadata"]["relevance_decision"]
        self.assertEqual(articles[0]["id"], decision["article_id"])
        self.assertTrue(decision["is_relevant"])
        self.assertEqual("speech_ai", decision["topic"])
        self.assertEqual(["Speech AI latency update", "Generic cloud funding"], [payload.title for payload in relevance_agent.payloads])
        self.assertEqual(1, len(rejected_logs))
        rejected_extra = json.loads(rejected_logs[0]["extra_json"])
        self.assertEqual("Generic cloud funding", rejected_extra["candidate"]["title"])
        self.assertFalse(rejected_extra["relevance_decision"]["is_relevant"])

    def test_store_candidates_logs_relevance_metrics_by_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            settings = Settings(database_path=db_path, **{"openai_api_key": TEST_OPENAI_KEY})
            source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")
            accepted = candidate(
                "Speech AI latency update",
                "https://example.com/speech",
                "Speech AI systems are improving response latency.",
            )
            rejected = candidate(
                "Generic cloud funding",
                "https://example.com/cloud",
                "A generic enterprise cloud funding article.",
            )
            relevance_agent = FakeRelevanceFilterAgent("Speech AI latency update")
            fetcher = FakeArticleFetcher(
                {
                    "https://example.com/speech": b"<html>speech</html>",
                    "https://example.com/cloud": b"<html>cloud</html>",
                }
            )
            extractor = FakeArticleExtractor(
                {
                    "https://example.com/speech": ExtractedArticle(
                        text="Speech AI systems are improving response latency.",
                        summary="Speech AI systems are improving response latency.",
                        language="en",
                        metadata={},
                    ),
                    "https://example.com/cloud": ExtractedArticle(
                        text="A generic enterprise cloud funding article.",
                        summary="A generic enterprise cloud funding article.",
                        language="en",
                        metadata={},
                    ),
                }
            )
            runner = CrawlRunner(
                settings,
                relevance_filter_agent=relevance_agent,
                article_fetcher=fetcher,
                article_extractor=extractor,
            )

            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([source])
                repo.create_run("run1", 1)

                runner._store_candidates(repo, "run1", source, [accepted, rejected])

                metric_log = connection.execute(
                    """
                    SELECT extra_json
                    FROM app_logs
                    WHERE event = 'relevance_source_metrics'
                    """
                ).fetchone()

        self.assertIsNotNone(metric_log)
        metrics = json.loads(metric_log["extra_json"])["metrics"]
        self.assertEqual("src", metrics["source_id"])
        self.assertEqual(2, metrics["sent_to_llm"])
        self.assertEqual(1, metrics["accepted"])
        self.assertEqual(1, metrics["rejected"])
        self.assertEqual(0.5, metrics["acceptance_rate"])
        self.assertEqual({"Not mainly Speech AI or Conversational AI.": 1}, metrics["top_reject_reasons"])

    def test_store_candidates_only_inserts_primary_relevant_articles_with_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            settings = Settings(database_path=db_path, **{"openai_api_key": TEST_OPENAI_KEY})
            primary = candidate(
                "Voice AI product launch",
                "https://example.com/voice",
                "A voice AI product improves speech recognition.",
            )
            secondary = candidate(
                "Generic AI platform with chatbot note",
                "https://example.com/platform",
                "A platform release briefly mentions chatbot support.",
            )
            missing_evidence = candidate(
                "Speech AI without evidence",
                "https://example.com/no-evidence",
                "This article claims speech AI relevance.",
            )
            relevance_agent = FixedDecisionRelevanceFilterAgent(
                {
                    "Voice AI product launch": ArticleRelevanceDecision(
                        article_id=0,
                        is_relevant=True,
                        topic="speech_ai",
                        topic_scope="speech_ai",
                        relevance_level="primary_relevant",
                        confidence=0.91,
                        matched_evidence=["improves speech recognition"],
                        reason="The main topic is Speech AI.",
                        reject_reason=None,
                    ),
                    "Generic AI platform with chatbot note": ArticleRelevanceDecision(
                        article_id=0,
                        is_relevant=True,
                        topic="conversational_ai",
                        topic_scope="conversational_ai",
                        relevance_level="secondary_relevant",
                        confidence=0.88,
                        matched_evidence=["briefly mentions chatbot support"],
                        reason="Chatbot is only a secondary mention.",
                        reject_reason="Not primarily about Conversational AI.",
                    ),
                    "Speech AI without evidence": ArticleRelevanceDecision(
                        article_id=0,
                        is_relevant=True,
                        topic="speech_ai",
                        topic_scope="speech_ai",
                        relevance_level="primary_relevant",
                        confidence=0.92,
                        matched_evidence=[],
                        reason="No evidence spans were returned.",
                        reject_reason=None,
                    ),
                }
            )
            fetcher = FakeArticleFetcher(
                {
                    "https://example.com/voice": b"<html>voice</html>",
                    "https://example.com/platform": b"<html>chatbot</html>",
                    "https://example.com/no-evidence": b"<html>speech</html>",
                }
            )
            extractor = FakeArticleExtractor(
                {
                    "https://example.com/voice": ExtractedArticle(
                        text="A voice AI product improves speech recognition.",
                        summary="A voice AI product improves speech recognition.",
                        language="en",
                        metadata={},
                    ),
                    "https://example.com/platform": ExtractedArticle(
                        text="A platform release briefly mentions chatbot support.",
                        summary="A platform release briefly mentions chatbot support.",
                        language="en",
                        metadata={},
                    ),
                    "https://example.com/no-evidence": ExtractedArticle(
                        text="This article claims speech AI relevance.",
                        summary="This article claims speech AI relevance.",
                        language="en",
                        metadata={},
                    ),
                }
            )
            runner = CrawlRunner(
                settings,
                relevance_filter_agent=relevance_agent,
                article_fetcher=fetcher,
                article_extractor=extractor,
            )
            source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")

            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([source])
                repo.create_run("run1", 1)

                inserted, duplicates = runner._store_candidates(
                    repo,
                    "run1",
                    source,
                    [primary, secondary, missing_evidence],
                )

                articles = repo.list_articles()
                rejected_logs = connection.execute(
                    """
                    SELECT extra_json
                    FROM app_logs
                    WHERE event = 'relevance_rejected'
                    ORDER BY id
                    """
                ).fetchall()

        self.assertEqual(1, inserted)
        self.assertEqual(0, duplicates)
        self.assertEqual(["Voice AI product launch"], [article["title"] for article in articles])
        decision = articles[0]["raw_metadata"]["relevance_decision"]
        self.assertEqual("primary_relevant", decision["relevance_level"])
        self.assertEqual(["improves speech recognition"], decision["matched_evidence"])
        self.assertEqual(2, len(rejected_logs))
        rejected_titles = [json.loads(row["extra_json"])["candidate"]["title"] for row in rejected_logs]
        self.assertEqual(["Generic AI platform with chatbot note", "Speech AI without evidence"], rejected_titles)

    def test_store_candidates_extracts_full_article_before_llm_and_insert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            settings = Settings(database_path=db_path, **{"openai_api_key": TEST_OPENAI_KEY})
            article = candidate(
                "Realtime voice AI release",
                "https://example.com/voice-ai",
                "Short feed summary.",
            )
            fetcher = FakeArticleFetcher({"https://example.com/voice-ai": b"<html>voice</html>"})
            extractor = FakeArticleExtractor(
                {
                    "https://example.com/voice-ai": ExtractedArticle(
                        text="Full article: realtime voice AI improves speech recognition latency. " * 20,
                        summary="Realtime voice AI improves speech recognition.",
                        language="en",
                        metadata={"title": "Realtime voice AI release"},
                    )
                }
            )
            relevance_agent = FakeRelevanceFilterAgent("Realtime voice AI release")
            runner = CrawlRunner(
                settings,
                relevance_filter_agent=relevance_agent,
                article_fetcher=fetcher,
                article_extractor=extractor,
            )
            source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")

            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([source])
                repo.create_run("run1", 1)

                inserted, duplicates = runner._store_candidates(repo, "run1", source, [article])

                articles = repo.list_articles()

        self.assertEqual(1, inserted)
        self.assertEqual(0, duplicates)
        self.assertEqual(["https://example.com/voice-ai"], fetcher.urls)
        self.assertEqual(["https://example.com/voice-ai"], extractor.urls)
        self.assertEqual(1, len(relevance_agent.payloads))
        self.assertIn("speech recognition latency", relevance_agent.payloads[0].full_text)
        self.assertIn("speech recognition latency", articles[0]["content_text"])
        self.assertEqual("en", articles[0]["language"])

    def test_store_candidates_passes_llm_audit_context_when_agent_supports_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            settings = Settings(database_path=db_path, **{"openai_api_key": TEST_OPENAI_KEY})
            article = candidate(
                "Speech AI latency update",
                "https://example.com/speech",
                "Speech AI systems are improving response latency.",
            )
            fetcher = FakeArticleFetcher({"https://example.com/speech": b"<html>speech</html>"})
            extractor = FakeArticleExtractor(
                {
                    "https://example.com/speech": ExtractedArticle(
                        text="Speech AI systems are improving response latency.",
                        summary="Speech AI systems are improving response latency.",
                        language="en",
                        metadata={},
                    )
                }
            )
            relevance_agent = AuditAwareRelevanceFilterAgent()
            runner = CrawlRunner(
                settings,
                relevance_filter_agent=relevance_agent,
                article_fetcher=fetcher,
                article_extractor=extractor,
            )
            source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")

            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([source])
                repo.create_run("run1", 1)

                runner._store_candidates(repo, "run1", source, [article])
                latest_llm_run = repo.get_latest_llm_run()

        self.assertEqual(1, len(relevance_agent.audit_contexts))
        self.assertEqual("run1", relevance_agent.audit_contexts[0]["run_id"])
        self.assertEqual(article.content_hash, relevance_agent.audit_contexts[0]["item_id"])
        self.assertIsNotNone(relevance_agent.audit_contexts[0]["audit_store"])
        self.assertIsNotNone(latest_llm_run)
        assert latest_llm_run is not None
        self.assertEqual("run1", latest_llm_run["run_id"])
        self.assertEqual("relevance_filter", latest_llm_run["agent"])
        self.assertEqual(article.content_hash, latest_llm_run["item_id"])
        self.assertTrue(latest_llm_run["validation_ok"])

    def test_store_candidates_falls_back_to_rss_summary_when_extracted_body_is_too_short(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            settings = Settings(database_path=db_path, **{"openai_api_key": TEST_OPENAI_KEY})
            article = candidate(
                "Speech AI summary-only story",
                "https://example.com/summary-only",
                "RSS summary says the release improves voice agents for speech AI workflows.",
            )
            fetcher = FakeArticleFetcher({"https://example.com/summary-only": b"<html>short</html>"})
            extractor = FakeArticleExtractor(
                {
                    "https://example.com/summary-only": ExtractedArticle(
                        text="Tiny body.",
                        summary=None,
                        language="en",
                        metadata={},
                    )
                }
            )
            relevance_agent = FakeRelevanceFilterAgent("Speech AI summary-only story")
            runner = CrawlRunner(
                settings,
                relevance_filter_agent=relevance_agent,
                article_fetcher=fetcher,
                article_extractor=extractor,
            )
            source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")

            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([source])
                repo.create_run("run1", 1)

                inserted, duplicates = runner._store_candidates(repo, "run1", source, [article])

                articles = repo.list_articles()

        self.assertEqual(1, inserted)
        self.assertEqual(0, duplicates)
        self.assertEqual(
            "RSS summary says the release improves voice agents for speech AI workflows.",
            relevance_agent.payloads[0].full_text,
        )
        self.assertEqual(
            "RSS summary says the release improves voice agents for speech AI workflows.",
            articles[0]["content_text"],
        )
        self.assertEqual("fallback", articles[0]["raw_metadata"]["extraction"]["status"])
        self.assertEqual("body_too_short", articles[0]["raw_metadata"]["extraction"]["fallback_reason"])
        self.assertTrue(articles[0]["raw_metadata"]["raw_payload_ref"])

    def test_store_candidates_skips_extract_failures_without_failing_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            settings = Settings(database_path=db_path, **{"openai_api_key": TEST_OPENAI_KEY})
            failing = candidate(
                "Voice AI page with broken html",
                "https://example.com/broken",
                "",
            )
            passing = candidate(
                "Speech AI latency update",
                "https://example.com/speech",
                "Speech AI systems are improving response latency.",
            )
            fetcher = FakeArticleFetcher(
                {
                    "https://example.com/broken": b"<html></html>",
                    "https://example.com/speech": b"<html>speech</html>",
                }
            )
            extractor = FakeArticleExtractor(
                {
                    "https://example.com/speech": ExtractedArticle(
                        text="Speech AI systems are improving response latency.",
                        summary="Speech AI systems are improving response latency.",
                        language="en",
                        metadata={},
                    )
                },
                failures={"https://example.com/broken"},
            )
            relevance_agent = FakeRelevanceFilterAgent("Speech AI latency update")
            runner = CrawlRunner(
                settings,
                relevance_filter_agent=relevance_agent,
                article_fetcher=fetcher,
                article_extractor=extractor,
            )
            source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")

            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([source])
                repo.create_run("run1", 1)

                inserted, duplicates = runner._store_candidates(repo, "run1", source, [failing, passing])

                articles = repo.list_articles()
                rejected_logs = connection.execute(
                    """
                    SELECT extra_json
                    FROM app_logs
                    WHERE event = 'relevance_rejected'
                    ORDER BY id
                    """
                ).fetchall()

        self.assertEqual(1, inserted)
        self.assertEqual(0, duplicates)
        self.assertEqual(["Speech AI latency update"], [payload.title for payload in relevance_agent.payloads])
        self.assertEqual(["Speech AI latency update"], [article["title"] for article in articles])
        self.assertEqual(1, len(rejected_logs))
        rejected_extra = json.loads(rejected_logs[0]["extra_json"])
        self.assertEqual("extraction_failed", rejected_extra["relevance_decision"]["reject_reason"])

    def test_store_candidates_skips_llm_failures_without_failing_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            settings = Settings(database_path=db_path, **{"openai_api_key": TEST_OPENAI_KEY})
            failing = candidate(
                "Voice AI article with transient LLM failure",
                "https://example.com/llm-failure",
                "Voice AI article.",
            )
            passing = candidate(
                "Speech AI latency update",
                "https://example.com/speech",
                "Speech AI systems are improving response latency.",
            )
            fetcher = FakeArticleFetcher(
                {
                    "https://example.com/llm-failure": b"<html>voice</html>",
                    "https://example.com/speech": b"<html>speech</html>",
                }
            )
            extractor = FakeArticleExtractor(
                {
                    "https://example.com/llm-failure": ExtractedArticle(
                        text="Voice AI article with enough extracted text.",
                        summary="Voice AI article.",
                        language="en",
                        metadata={},
                    ),
                    "https://example.com/speech": ExtractedArticle(
                        text="Speech AI systems are improving response latency.",
                        summary="Speech AI systems are improving response latency.",
                        language="en",
                        metadata={},
                    ),
                }
            )
            relevance_agent = FailingOnceRelevanceFilterAgent(
                failing_title="Voice AI article with transient LLM failure",
                accepted_title="Speech AI latency update",
            )
            runner = CrawlRunner(
                settings,
                relevance_filter_agent=relevance_agent,
                article_fetcher=fetcher,
                article_extractor=extractor,
            )
            source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")

            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([source])
                repo.create_run("run1", 1)

                inserted, duplicates = runner._store_candidates(repo, "run1", source, [failing, passing])

                articles = repo.list_articles()
                rejected_logs = connection.execute(
                    """
                    SELECT extra_json
                    FROM app_logs
                    WHERE event = 'relevance_rejected'
                    ORDER BY id
                    """
                ).fetchall()

        self.assertEqual(1, inserted)
        self.assertEqual(0, duplicates)
        self.assertEqual(["Speech AI latency update"], [article["title"] for article in articles])
        self.assertEqual(
            ["Voice AI article with transient LLM failure", "Speech AI latency update"],
            [payload.title for payload in relevance_agent.payloads],
        )
        self.assertEqual(1, len(rejected_logs))
        rejected_extra = json.loads(rejected_logs[0]["extra_json"])
        self.assertEqual("llm_classification_failed", rejected_extra["relevance_decision"]["reject_reason"])


if __name__ == "__main__":
    unittest.main()
