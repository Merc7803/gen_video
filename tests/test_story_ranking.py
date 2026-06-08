import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

from crawling_agent.ranking.story import (
    LLMRankingResponseError,
    OpenAIRankingClient,
    evaluate_ranking_precision,
    rank_articles,
    rank_articles_with_llm,
    score_article,
    write_ranked_preview,
    write_ranked_stories,
)


NOW = datetime(2026, 6, 4, 12, 0, tzinfo=timezone.utc)


def relevance_decision(**overrides):
    base = {
        "article_id": 1,
        "is_relevant": True,
        "topic": "speech_ai",
        "confidence": 0.88,
        "reason": "LLM accepted this article for Speech AI coverage.",
        "reject_reason": None,
        "topic_scope": "speech_ai",
        "relevance_level": "primary_relevant",
        "matched_evidence": ["speech recognition and text to speech"],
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

    def test_llm_ranking_selects_top_three_and_preserves_pipeline_format(self) -> None:
        client = Mock()
        client.rank.return_value = {
            "ranked_items": [
                {
                    "article_id": 3,
                    "rank": 1,
                    "video_worthiness_score": 0.96,
                    "topic_fit_score": 0.98,
                    "newsworthiness_score": 0.93,
                    "evidence_score": 0.92,
                    "freshness_score": 0.9,
                    "reason": "Clear voice agent product update with strong evidence.",
                    "best_angle": "Voice agents are becoming production-ready.",
                    "risks": ["Needs source card for product claim."],
                },
                {
                    "article_id": 1,
                    "rank": 2,
                    "video_worthiness_score": 0.88,
                    "topic_fit_score": 0.94,
                    "newsworthiness_score": 0.81,
                    "evidence_score": 0.9,
                    "freshness_score": 0.82,
                    "reason": "Strong Speech AI evidence.",
                    "best_angle": "Speech recognition is getting faster.",
                    "risks": [],
                },
                {
                    "article_id": 2,
                    "rank": 3,
                    "video_worthiness_score": 0.72,
                    "topic_fit_score": 0.8,
                    "newsworthiness_score": 0.68,
                    "evidence_score": 0.75,
                    "freshness_score": 0.7,
                    "reason": "Useful but less novel.",
                    "best_angle": "TTS quality keeps improving.",
                    "risks": ["Less surprising than the top story."],
                },
            ]
        }
        articles = [
            article(id=1, title="Speech AI launch"),
            article(id=2, title="TTS quality update"),
            article(id=3, title="Voice agent platform update"),
            article(id=4, title="Generic AI infra", raw_metadata={}),
        ]

        ranked = rank_articles_with_llm(
            articles,
            {"official-src": source()},
            client=client,
            model="gpt-test",
            top=3,
            candidate_limit=20,
            run_id="run-1",
        )

        self.assertEqual([story.article_id for story in ranked.stories], [3, 1, 2])
        self.assertEqual(ranked.filter_policy, "llm_first_speech_conversation_ai")
        self.assertEqual(ranked.input_count, 4)
        self.assertEqual(ranked.eligible_count, 3)
        self.assertEqual(ranked.filtered_out_count, 1)
        payload = ranked[0].to_dict()
        self.assertEqual(1, payload["rank"])
        self.assertEqual(96.0, payload["total_score"])
        self.assertEqual(0.96, payload["scores"]["video_worthiness"])
        self.assertEqual("Voice agents are becoming production-ready.", payload["best_angle"])
        self.assertEqual(["Needs source card for product claim."], payload["risks"])
        self.assertEqual(["speech recognition and text to speech"], payload["matched_evidence"])
        self.assertEqual(0.88, payload["confidence"])
        self.assertTrue(payload["claims"][0]["citations"])
        prompt_input = client.rank.call_args.kwargs["payload"]
        self.assertEqual(3, len(prompt_input["candidates"]))
        self.assertLessEqual(len(prompt_input["candidates"][0]["content_text"]), 2000)

    def test_llm_ranking_rejects_article_ids_not_in_input(self) -> None:
        client = Mock()
        client.rank.return_value = {
            "ranked_items": [
                {
                    "article_id": 999,
                    "rank": 1,
                    "video_worthiness_score": 0.9,
                    "topic_fit_score": 0.9,
                    "newsworthiness_score": 0.9,
                    "evidence_score": 0.9,
                    "freshness_score": 0.9,
                    "reason": "Not in input.",
                    "best_angle": "Invalid.",
                    "risks": [],
                }
            ]
        }

        with self.assertRaisesRegex(LLMRankingResponseError, "not present in ranking input"):
            rank_articles_with_llm(
                [article(id=1)],
                {"official-src": source()},
                client=client,
                model="gpt-test",
                top=3,
                run_id="run-1",
            )

    def test_write_ranked_preview_exports_manual_review_markdown(self) -> None:
        client = Mock()
        client.rank.return_value = {
            "ranked_items": [
                {
                    "article_id": 1,
                    "rank": 1,
                    "video_worthiness_score": 0.91,
                    "topic_fit_score": 0.96,
                    "newsworthiness_score": 0.82,
                    "evidence_score": 0.88,
                    "freshness_score": 0.75,
                    "reason": "Voice AI story with concrete evidence.",
                    "best_angle": "A practical Speech AI update.",
                    "risks": ["Verify product claim."],
                }
            ]
        }
        ranked = rank_articles_with_llm([article()], {"official-src": source()}, client=client, model="gpt-test")

        with tempfile.TemporaryDirectory() as tmp:
            preview_path = Path(tmp) / "preview.md"
            write_ranked_preview(ranked, preview_path)
            preview = preview_path.read_text(encoding="utf-8")

        self.assertIn("# Ranked Stories Preview", preview)
        self.assertIn("New speech AI model for real-time conversation", preview)
        self.assertIn("official-src", preview)
        self.assertIn("91.0", preview)
        self.assertIn("speech_ai", preview)
        self.assertIn("0.88", preview)
        self.assertIn("Voice AI story with concrete evidence.", preview)
        self.assertIn("https://example.com/story", preview)

    def test_evaluate_ranking_precision_reports_top_one_and_top_three(self) -> None:
        metrics = evaluate_ranking_precision(
            ranked_article_ids=[3, 2, 1],
            relevant_article_ids={1, 3, 5},
        )

        self.assertEqual(1.0, metrics["precision_at_1"])
        self.assertEqual(2 / 3, metrics["precision_at_3"])
        self.assertEqual(3, metrics["evaluated_count"])

    def test_ranking_eval_fixture_covers_voice_and_generic_ai_cases(self) -> None:
        fixture_path = Path("tests/fixtures/ranking_eval_set.json")
        payload = json.loads(fixture_path.read_text(encoding="utf-8"))

        labels = {item["label"] for item in payload["items"]}

        self.assertIn("speech_ai", labels)
        self.assertIn("voice_conversation_ai", labels)
        self.assertIn("generic_ai", labels)
        self.assertIn("out_of_scope", labels)
        self.assertGreaterEqual(len(payload["items"]), 4)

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

    def test_ranking_cli_supports_llm_strategy_and_preview_output(self) -> None:
        from crawling_agent.ranking.__main__ import main

        repository = Mock()
        repository.list_articles.return_value = [article()]
        repository.list_sources.return_value = [source()]
        client = Mock()
        client.rank.return_value = {
            "ranked_items": [
                {
                    "article_id": 1,
                    "rank": 1,
                    "video_worthiness_score": 0.9,
                    "topic_fit_score": 0.95,
                    "newsworthiness_score": 0.8,
                    "evidence_score": 0.88,
                    "freshness_score": 0.78,
                    "reason": "Best voice AI story.",
                    "best_angle": "Voice AI gets practical.",
                    "risks": [],
                }
            ]
        }

        with tempfile.TemporaryDirectory() as tmp:
            output_path = Path(tmp) / "ranked.json"
            preview_path = Path(tmp) / "preview.md"
            stdout = io.StringIO()
            with (
                patch("crawling_agent.ranking.__main__.Settings") as settings_cls,
                patch("crawling_agent.ranking.__main__.initialize_database"),
                patch("crawling_agent.ranking.__main__.connect"),
                patch("crawling_agent.ranking.__main__.Repository", return_value=repository),
                patch("crawling_agent.ranking.__main__.OpenAIRankingClient", return_value=client),
                contextlib.redirect_stdout(stdout),
            ):
                setattr(settings_cls.from_env.return_value, "openai_" + "api_key", "unit-test-placeholder")
                settings_cls.from_env.return_value.database_path = Path("test.sqlite3")
                exit_code = main(
                    [
                        "--strategy",
                        "llm",
                        "--limit",
                        "10",
                        "--top",
                        "3",
                        "--output",
                        str(output_path),
                        "--preview-output",
                        str(preview_path),
                    ]
                )

            payload = json.loads(output_path.read_text(encoding="utf-8"))
            preview = preview_path.read_text(encoding="utf-8")

        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["filter_policy"], "llm_first_speech_conversation_ai")
        self.assertIn("Best voice AI story.", preview)
        output = stdout.getvalue()
        self.assertIn("[rank] 0% Loading settings and database", output)
        self.assertIn("[rank] 25% Loaded 1 articles", output)
        self.assertIn("[rank] 50% Calling LLM Ranking Agent", output)
        self.assertIn("[rank] 85% Writing ranked story outputs", output)
        self.assertIn("[rank] 100% Ranked stories written", output)
        client.rank.assert_called_once()

    def test_openai_ranking_client_retries_read_timeout(self) -> None:
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "output": [
                {
                    "content": [
                        {
                            "text": json.dumps(
                                {
                                    "ranked_items": [
                                        {
                                            "article_id": 1,
                                            "rank": 1,
                                            "video_worthiness_score": 0.9,
                                            "topic_fit_score": 0.9,
                                            "newsworthiness_score": 0.9,
                                            "evidence_score": 0.9,
                                            "freshness_score": 0.9,
                                            "reason": "Strong voice AI story.",
                                            "best_angle": "Voice AI improves.",
                                            "risks": [],
                                        }
                                    ]
                                }
                            )
                        }
                    ]
                }
            ]
        }

        progress_events: list[str] = []
        client = OpenAIRankingClient(
            api_key="unit-test-placeholder",
            timeout_seconds=1,
            max_attempts=2,
            retry_delay_seconds=0,
            progress_callback=progress_events.append,
        )
        with patch(
            "crawling_agent.ranking.story.httpx.post",
            side_effect=[httpx.ReadTimeout("slow response"), response],
        ) as post:
            payload = client.rank(model="gpt-test", prompt="rank", payload={"candidates": []})

        self.assertEqual(2, post.call_count)
        self.assertIn("ranked_items", payload)
        self.assertEqual(
            [
                "OpenAI ranking request attempt 1/2",
                "OpenAI ranking request attempt 2/2",
            ],
            progress_events,
        )


if __name__ == "__main__":
    unittest.main()
