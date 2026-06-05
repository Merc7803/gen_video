from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from crawling_agent.config import Settings
from crawling_agent.domain import ArticleCandidate, Source, utc_now
from crawling_agent.extraction import canonicalize_url, content_hash
from crawling_agent.extraction.llm_payload import ArticleLLMPayload
from crawling_agent.relevance import ArticleRelevanceDecision
from crawling_agent.storage import Repository, connect, initialize_database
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
            runner = CrawlRunner(settings, relevance_filter_agent=relevance_agent)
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
            runner = CrawlRunner(settings, relevance_filter_agent=relevance_agent)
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


if __name__ == "__main__":
    unittest.main()
