from __future__ import annotations

import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Any
import os
from unittest.mock import patch

import httpx

from crawling_agent.config import Settings
from crawling_agent.domain import Source
from crawling_agent.extraction import ArticleLLMPayload
from crawling_agent.relevance import (
    ArticleRelevanceDecision,
    OpenAIRelevanceClient,
    RelevanceFilterAgent,
    RelevanceFilterConfigurationError,
    RelevanceFilterConfig,
    RelevanceFilterResponseError,
    build_relevance_prompt,
)
from crawling_agent.storage import Repository, connect, initialize_database


TEST_OPENAI_KEY = "test-" + "key"


class FakeRelevanceClient:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.requests: list[dict[str, Any]] = []

    def classify(self, *, model: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.requests.append({"model": model, "prompt": prompt, "payload": payload})
        return self.response


def payload(article_id: int = 7) -> ArticleLLMPayload:
    return ArticleLLMPayload(
        article_id=article_id,
        title="OpenAI improves speech model latency",
        summary="Speech model update focuses on responsiveness.",
        source_id="openai-news",
        url="https://openai.com/news/speech",
        published_at="2026-06-04T08:00:00+00:00",
        content_text="The article explains lower latency for speech AI systems.",
    )


@contextmanager
def isolated_env(*keys: str):
    previous = {key: os.environ.get(key) for key in keys}
    for key in keys:
        os.environ.pop(key, None)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class RelevanceFilterTests(unittest.TestCase):
    def test_settings_load_relevance_filter_config_from_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text(
                "\n".join(
                    [
                        "OPENAI_API_KEY" + "=" + TEST_OPENAI_KEY,
                        "RELEVANCE_FILTER_MODEL=gpt-test",
                        "RELEVANCE_FILTER_CONFIDENCE_THRESHOLD=0.82",
                    ]
                ),
                encoding="utf-8",
            )

            with isolated_env(
                "OPENAI_API_KEY",
                "RELEVANCE_FILTER_MODEL",
                "RELEVANCE_FILTER_CONFIDENCE_THRESHOLD",
            ):
                settings = Settings.from_env(env_path)

        self.assertEqual(TEST_OPENAI_KEY, settings.openai_api_key)
        self.assertEqual("gpt-test", settings.relevance_filter_model)
        self.assertEqual(0.82, settings.relevance_filter_confidence_threshold)

    def test_missing_openai_key_fails_fast(self) -> None:
        config = RelevanceFilterConfig(None, model="gpt-test", confidence_threshold=0.7)

        with self.assertRaisesRegex(RelevanceFilterConfigurationError, "OPENAI_API_KEY"):
            RelevanceFilterAgent(config=config, client=FakeRelevanceClient({}))

    def test_prompt_requires_speech_or_conversational_ai_structured_json(self) -> None:
        prompt = build_relevance_prompt()

        self.assertIn("Speech AI", prompt)
        self.assertIn("Conversational AI", prompt)
        self.assertIn("is_relevant", prompt)
        self.assertIn("confidence", prompt)

    def test_prompt_limits_conversational_ai_to_voice_or_audio_scope(self) -> None:
        prompt = build_relevance_prompt()

        self.assertIn("voice/audio/speech", prompt)
        self.assertIn("Reject text-only chatbots", prompt)
        self.assertIn("voice agents", prompt)

    def test_classifies_payload_and_applies_confidence_threshold(self) -> None:
        client = FakeRelevanceClient(
            {
                "is_relevant": True,
                "topic": "speech_ai",
                "topic_scope": "speech_ai",
                "relevance_level": "primary_relevant",
                "confidence": 0.91,
                "matched_evidence": ["The article discusses speech model latency."],
                "reason": "Article discusses speech model latency.",
                "reject_reason": None,
            }
        )
        agent = RelevanceFilterAgent(
            config=RelevanceFilterConfig(TEST_OPENAI_KEY, model="gpt-test", confidence_threshold=0.7),
            client=client,
        )

        decision = agent.classify(payload())

        self.assertEqual(
            ArticleRelevanceDecision(
                article_id=7,
                is_relevant=True,
                topic="speech_ai",
                topic_scope="speech_ai",
                relevance_level="primary_relevant",
                confidence=0.91,
                matched_evidence=["The article discusses speech model latency."],
                reason="Article discusses speech model latency.",
                reject_reason=None,
            ),
            decision,
        )
        self.assertTrue(decision.passes_threshold(0.7))
        self.assertEqual("gpt-test", client.requests[0]["model"])

    def test_classifies_secondary_relevant_story_without_passing_primary_gate(self) -> None:
        client = FakeRelevanceClient(
            {
                "is_relevant": True,
                "topic": "conversational_ai",
                "topic_scope": "conversational_ai",
                "relevance_level": "secondary_relevant",
                "confidence": 0.86,
                "matched_evidence": ["The article briefly mentions chatbot support."],
                "reason": "Conversational AI is mentioned but not the main focus.",
                "reject_reason": "Not primarily about Speech AI or Conversational AI.",
            }
        )
        agent = RelevanceFilterAgent(
            config=RelevanceFilterConfig(TEST_OPENAI_KEY, model="gpt-test", confidence_threshold=0.7),
            client=client,
        )

        decision = agent.classify(payload())

        self.assertEqual("secondary_relevant", decision.relevance_level)
        self.assertFalse(decision.passes_threshold(0.7))
        self.assertEqual(["The article briefly mentions chatbot support."], decision.matched_evidence)

    def test_rejects_relevant_response_without_matched_evidence(self) -> None:
        client = FakeRelevanceClient(
            {
                "is_relevant": True,
                "topic": "speech_ai",
                "topic_scope": "speech_ai",
                "relevance_level": "primary_relevant",
                "confidence": 0.91,
                "matched_evidence": [],
                "reason": "Claims Speech AI relevance without evidence.",
                "reject_reason": None,
            }
        )
        agent = RelevanceFilterAgent(
            config=RelevanceFilterConfig(TEST_OPENAI_KEY, model="gpt-test", confidence_threshold=0.7),
            client=client,
        )

        with self.assertRaisesRegex(RelevanceFilterResponseError, "matched_evidence"):
            agent.classify(payload())

    def test_rejects_non_boolean_relevance_response(self) -> None:
        client = FakeRelevanceClient(
            {
                "is_relevant": "false",
                "topic": "speech_ai",
                "confidence": 0.91,
                "reason": "Article discusses speech model latency.",
                "reject_reason": None,
            }
        )
        agent = RelevanceFilterAgent(
            config=RelevanceFilterConfig(TEST_OPENAI_KEY, model="gpt-test", confidence_threshold=0.7),
            client=client,
        )

        with self.assertRaisesRegex(RelevanceFilterResponseError, "is_relevant"):
            agent.classify(payload())

    def test_rejects_topic_outside_speech_or_conversational_ai_scope(self) -> None:
        client = FakeRelevanceClient(
            {
                "is_relevant": True,
                "topic": "generic_ai",
                "confidence": 0.91,
                "reason": "Article discusses generic AI.",
                "reject_reason": None,
            }
        )
        agent = RelevanceFilterAgent(
            config=RelevanceFilterConfig(TEST_OPENAI_KEY, model="gpt-test", confidence_threshold=0.7),
            client=client,
        )

        with self.assertRaisesRegex(RelevanceFilterResponseError, "topic"):
            agent.classify(payload())

    def test_rejects_confidence_outside_unit_interval(self) -> None:
        client = FakeRelevanceClient(
            {
                "is_relevant": True,
                "topic": "speech_ai",
                "confidence": 1.2,
                "reason": "Article discusses speech model latency.",
                "reject_reason": None,
            }
        )
        agent = RelevanceFilterAgent(
            config=RelevanceFilterConfig(TEST_OPENAI_KEY, model="gpt-test", confidence_threshold=0.7),
            client=client,
        )

        with self.assertRaisesRegex(RelevanceFilterResponseError, "confidence"):
            agent.classify(payload())

    def test_low_confidence_decision_does_not_pass(self) -> None:
        decision = ArticleRelevanceDecision(
            article_id=7,
            is_relevant=True,
            topic="speech_ai",
            confidence=0.4,
            reason="Weak signal.",
            reject_reason=None,
        )

        self.assertFalse(decision.passes_threshold(0.7))

    def test_openai_client_retries_transient_503_before_returning_json(self) -> None:
        request = httpx.Request("POST", "https://api.openai.com/v1/responses")
        transient_failure = httpx.Response(503, request=request, text="temporarily unavailable")
        success = httpx.Response(
            200,
            request=request,
            json={
                "output_text": (
                    '{"is_relevant": false, "topic": null, "confidence": 0.1, '
                    '"reason": "Out of scope.", "reject_reason": "generic_ai", '
                    '"topic_scope": "out_of_scope", "relevance_level": "out_of_scope", '
                    '"matched_evidence": []}'
                )
            },
        )
        client = OpenAIRelevanceClient(api_key=TEST_OPENAI_KEY, retry_delay_seconds=0.0)

        with patch("crawling_agent.relevance.filter.httpx.post", side_effect=[transient_failure, success]) as post:
            result = client.classify(model="gpt-test", prompt="prompt", payload={"title": "Generic AI"})

        self.assertEqual(2, post.call_count)
        self.assertFalse(result["is_relevant"])
        self.assertEqual("generic_ai", result["reject_reason"])

    def test_repository_saves_decision_for_audit_debug(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([Source(id="src", name="Source", type="rss", url="https://example.com/feed")])
                repo.connection.execute(
                    """
                    INSERT INTO articles (
                      id, title, url, canonical_url, content_hash, source_id,
                      published_at, discovered_at, raw_metadata_json, created_at
                    )
                    VALUES (
                      7, 'Speech story', 'https://example.com/speech',
                      'https://example.com/speech', 'hash', 'src',
                      NULL, '2026-06-05T00:00:00+00:00', '{}',
                      '2026-06-05T00:00:00+00:00'
                    )
                    """
                )
                repo.connection.commit()
                decision = ArticleRelevanceDecision(
                    article_id=7,
                    is_relevant=True,
                    topic="speech_ai",
                    confidence=0.88,
                    reason="Mentions speech AI.",
                    reject_reason=None,
                )

                repo.save_article_relevance_decision(7, decision.to_dict())

                article = repo.get_article(7)

        self.assertEqual(decision.to_dict(), article["raw_metadata"]["relevance_decision"])


if __name__ == "__main__":
    unittest.main()
