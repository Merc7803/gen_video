import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from crawling_agent.ranking.story import rank_articles, score_article, write_ranked_stories


NOW = datetime(2026, 6, 4, 12, 0, tzinfo=timezone.utc)


def relevance_decision(**overrides):
    base = {
        "article_id": 1,
        "is_relevant": True,
        "topic": "speech_ai",
        "confidence": 0.88,
        "reason": "LLM accepted this article for Speech AI coverage.",
        "reject_reason": None,
    }
    base.update(overrides)
    return base


def article(**overrides):
    base = {
        "id": 1,
        "title": "New speech AI model for real-time conversation",
        "url": "https://example.com/story",
        "source_id": "official-src",
        "published_at": (NOW - timedelta(hours=2)).isoformat(),
        "discovered_at": NOW.isoformat(),
        "summary": "Voice assistant update for conversational AI.",
        "content_text": "The story describes speech recognition, text to speech, and chatbot usage.",
    }
    base.update(overrides)
    if "raw_metadata" not in overrides:
        base["raw_metadata"] = {"relevance_decision": relevance_decision(article_id=base["id"])}
    return base


def source(**overrides):
    base = {
        "id": "official-src",
        "name": "Official Source",
        "metadata": {"tier": "official", "evidence_policy": "claim_source"},
    }
    base.update(overrides)
    return base


class StoryRankingTests(unittest.TestCase):
    def test_official_source_scores_higher_than_community_source(self) -> None:
        official = score_article(article(), source(), now=NOW)
        community = score_article(
            article(source_id="community-src"),
            source(
                id="community-src",
                metadata={"tier": "community_discovery", "evidence_policy": "discovery_only"},
            ),
            now=NOW,
        )

        self.assertGreater(official.scores["source_quality"], community.scores["source_quality"])
        self.assertGreater(official.scores["evidence_availability"], community.scores["evidence_availability"])

    def test_speech_and_conversation_keywords_raise_relevance(self) -> None:
        relevant = score_article(article(), source(), now=NOW)
        generic = score_article(
            article(
                title="Generic AI funding round",
                summary="A broad startup funding story.",
                content_text="The article discusses enterprise software budgets.",
            ),
            source(),
            now=NOW,
        )

        self.assertGreater(relevant.scores["relevance"], generic.scores["relevance"])

    def test_recent_articles_score_higher_than_old_articles(self) -> None:
        recent = score_article(article(published_at=(NOW - timedelta(hours=1)).isoformat()), source(), now=NOW)
        old = score_article(article(published_at=(NOW - timedelta(days=10)).isoformat()), source(), now=NOW)

        self.assertGreater(recent.scores["recency"], old.scores["recency"])

    def test_rank_articles_returns_top_items_with_score_breakdown(self) -> None:
        ranked = rank_articles(
            [
                article(id=1, title="Speech AI launch"),
                article(id=2, title="Unrelated cloud pricing", summary="", content_text="Cloud storage pricing."),
            ],
            {"official-src": source()},
            top=1,
            now=NOW,
        )

        self.assertEqual(len(ranked), 1)
        payload = ranked[0].to_dict()
        self.assertEqual(payload["article_id"], 1)
        self.assertIn("total_score", payload)
        self.assertIn("recency", payload["scores"])
        self.assertIn("relevance", payload["scores"])
        self.assertTrue(payload["reasons"])

    def test_rank_articles_filters_out_unrelated_ai_stories(self) -> None:
        ranked = rank_articles(
            [
                article(id=1, title="Speech AI launch"),
                article(
                    id=2,
                    title="Generic AI funding round",
                    summary="A startup raised new capital.",
                    content_text="The article discusses valuation and enterprise software budgets.",
                    raw_metadata={
                        "relevance_decision": relevance_decision(
                            article_id=2,
                            is_relevant=False,
                            topic=None,
                            confidence=0.12,
                            reason="Rejected by LLM gate.",
                            reject_reason="Not Speech AI or Conversational AI.",
                        )
                    },
                ),
            ],
            {"official-src": source()},
            top=3,
            now=NOW,
        )

        self.assertEqual([story.article_id for story in ranked.stories], [1])
        self.assertEqual(ranked.input_count, 2)
        self.assertEqual(ranked.eligible_count, 1)
        self.assertEqual(ranked.filtered_out_count, 1)
        self.assertEqual(ranked.filter_policy, "strict_speech_conversation_ai")

    def test_rank_articles_requires_llm_relevance_gate(self) -> None:
        ranked = rank_articles(
            [
                article(id=1, title="Speech AI launch"),
                article(id=2, title="Voice assistant update missing decision", raw_metadata={}),
            ],
            {"official-src": source()},
            top=3,
            now=NOW,
        )

        self.assertEqual([story.article_id for story in ranked.stories], [1])
        self.assertEqual(ranked.eligible_count, 1)
        self.assertEqual(ranked.filtered_out_count, 1)

    def test_rank_articles_accepts_llm_relevant_story_without_keyword_match(self) -> None:
        ranked = rank_articles(
            [
                article(
                    id=1,
                    title="Enterprise product update",
                    summary="The release focuses on customer support automation.",
                    content_text="The product update improves support workflows.",
                    raw_metadata={
                        "relevance_decision": relevance_decision(
                            article_id=1,
                            is_relevant=True,
                            topic="conversational_ai",
                            confidence=0.92,
                            reason="LLM identified a conversational AI support assistant update.",
                        )
                    },
                )
            ],
            {"official-src": source()},
            top=1,
            now=NOW,
        )

        self.assertEqual([story.article_id for story in ranked.stories], [1])
        self.assertGreaterEqual(ranked[0].scores["relevance"], 0.92)

    def test_ranked_stories_include_claim_level_citations(self) -> None:
        ranked = rank_articles([article()], {"official-src": source()}, top=1, now=NOW)

        payload = ranked[0].to_dict()
        self.assertTrue(payload["claims"])
        for claim in payload["claims"]:
            self.assertTrue(claim["text"])
            self.assertTrue(claim["citations"])
            for citation in claim["citations"]:
                self.assertEqual(citation["url"], "https://example.com/story")
                self.assertEqual(citation["source_id"], "official-src")
                self.assertEqual(citation["title"], "New speech AI model for real-time conversation")

    def test_ranked_story_output_preserves_extracted_article_content(self) -> None:
        ranked = rank_articles(
            [
                article(
                    summary="The source summary mentions a real-time voice assistant.",
                    content_text="Full extracted article text about speech recognition and text to speech.",
                )
            ],
            {"official-src": source()},
            top=1,
            now=NOW,
        )

        payload = ranked[0].to_dict()

        self.assertEqual("The source summary mentions a real-time voice assistant.", payload["summary"])
        self.assertEqual(
            "Full extracted article text about speech recognition and text to speech.",
            payload["content_text"],
        )
        self.assertEqual(article()["published_at"], payload["published_at"])

    def test_write_ranked_stories_persists_latest_json(self) -> None:
        ranked = rank_articles([article()], {"official-src": source()}, top=1, now=NOW)

        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "latest.json"
            write_ranked_stories(ranked, output_path)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(payload["stories"][0]["article_id"], 1)
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["filter_policy"], "strict_speech_conversation_ai")
        self.assertEqual(payload["eligible_count"], 1)
        self.assertEqual(payload["filtered_out_count"], 0)
        self.assertTrue(payload["stories"][0]["claims"][0]["citations"])

    def test_ranking_cli_rejects_negative_top(self) -> None:
        from crawling_agent.ranking.__main__ import main

        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:
                main(["--top", "-1"])

        self.assertEqual(exc.exception.code, 2)

    def test_ranking_cli_writes_output_file(self) -> None:
        from crawling_agent.ranking.__main__ import main

        repository = Mock()
        repository.list_articles.return_value = [article()]
        repository.list_sources.return_value = [source()]

        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "ranked.json"
            with (
                patch("crawling_agent.ranking.__main__.Settings"),
                patch("crawling_agent.ranking.__main__.initialize_database"),
                patch("crawling_agent.ranking.__main__.connect"),
                patch("crawling_agent.ranking.__main__.Repository", return_value=repository),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                exit_code = main(["--limit", "10", "--top", "1", "--output", str(output_path)])

            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["filter_policy"], "strict_speech_conversation_ai")
        repository.list_articles.assert_called_once()


if __name__ == "__main__":
    unittest.main()
