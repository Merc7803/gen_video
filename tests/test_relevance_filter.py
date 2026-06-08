from __future__ import annotations

import tempfile
import unittest
import json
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
    KeywordRelevanceFilterAgent,
    OpenAIRelevanceClient,
    RelevanceFilterAgent,
    RelevanceFilterConfigurationError,
    RelevanceFilterConfig,
    RelevanceFilterResponseError,
    build_relevance_prompt,
)
from crawling_agent.storage import Repository, connect, initialize_database
from crawling_agent.storage.llm_runs import LLMRunStore


TEST_OPENAI_KEY = "test-" + "key"


class FakeRelevanceClient:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.requests: list[dict[str, Any]] = []

    def classify(self, *, model: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.requests.append({"model": model, "prompt": prompt, "payload": payload})
        return self.response


def payload(
    article_id: int = 7,
    *,
    title: str = "OpenAI improves speech model latency",
    content_text: str = "The article explains lower latency for speech AI systems.",
) -> ArticleLLMPayload:
    return ArticleLLMPayload(
        article_id=article_id,
        title=title,
        summary="Speech model update focuses on responsiveness.",
        source_id="openai-news",
        url="https://openai.com/news/speech",
        published_at="2026-06-04T08:00:00+00:00",
        content_text=content_text,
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
                        "RELEVANCE_FILTER_MODE=keyword",
                    ]
                ),
                encoding="utf-8",
            )

            with isolated_env(
                "OPENAI_API_KEY",
                "RELEVANCE_FILTER_MODEL",
                "RELEVANCE_FILTER_CONFIDENCE_THRESHOLD",
                "RELEVANCE_FILTER_MODE",
            ):
                settings = Settings.from_env(env_path)

        self.assertEqual(TEST_OPENAI_KEY, settings.openai_api_key)
        self.assertEqual("gpt-test", settings.relevance_filter_model)
        self.assertEqual(0.82, settings.relevance_filter_confidence_threshold)
        self.assertEqual("keyword", settings.relevance_filter_mode)

    def test_missing_openai_key_fails_fast(self) -> None:
        config = RelevanceFilterConfig(None, model="gpt-test", confidence_threshold=0.7)

        with self.assertRaisesRegex(RelevanceFilterConfigurationError, "OPENAI_API_KEY"):
            RelevanceFilterAgent(config=config, client=FakeRelevanceClient({}))

    def test_prompt_requires_speech_or_conversational_ai_structured_json(self) -> None:
        prompt = build_relevance_prompt()

        self.assertIn("Speech AI", prompt)
        self.assertIn("Conversational AI", prompt)
        self.assertIn("decision", prompt)
        self.assertIn("confidence", prompt)

    def test_prompt_limits_conversational_ai_to_voice_or_audio_scope(self) -> None:
        prompt = build_relevance_prompt()

        self.assertIn("voice/audio/speech", prompt)
        self.assertIn("Reject text-only chatbots", prompt)
        self.assertIn("voice agents", prompt)

    def test_classifies_payload_and_applies_confidence_threshold(self) -> None:
        client = FakeRelevanceClient(
            {
                "decision": "accept",
                "topic_scope": "speech_ai",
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

    def test_classification_records_llm_audit_artifact_when_context_is_provided(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeRelevanceClient(
                {
                    "decision": "accept",
                    "topic_scope": "speech_ai",
                    "confidence": 0.91,
                    "matched_evidence": ["The article discusses speech model latency."],
                    "reason": "Article discusses speech model latency.",
                    "reject_reason": None,
                }
            )
            audit_store = LLMRunStore(Path(tmp) / "llm-runs")
            agent = RelevanceFilterAgent(
                config=RelevanceFilterConfig(TEST_OPENAI_KEY, model="gpt-test", confidence_threshold=0.7),
                client=client,
            )

            agent.classify(
                payload(),
                run_id="run-1",
                item_id="article-7",
                audit_store=audit_store,
            )

            artifact_path = Path(tmp) / "llm-runs" / "run-1" / "relevance_filter" / "article-7.json"
            artifact = json.loads(artifact_path.read_text(encoding="utf-8"))

        self.assertEqual("gpt-test", artifact["model"])
        self.assertEqual(client.response, artifact["raw_response"])
        self.assertEqual(7, artifact["prompt_input"]["article_id"])
        self.assertEqual("accept", artifact["normalized_output"]["decision"])
        self.assertEqual({"ok": True, "errors": []}, artifact["validation"])

    def test_classifies_secondary_relevant_story_without_passing_primary_gate(self) -> None:
        client = FakeRelevanceClient(
            {
                "decision": "accept",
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
                "decision": "accept",
                "topic_scope": "speech_ai",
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

    def test_classification_records_failure_artifact_when_response_validation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = FakeRelevanceClient(
                {
                    "decision": "accept",
                    "topic_scope": "speech_ai",
                    "confidence": 0.91,
                    "matched_evidence": [],
                    "reason": "Claims Speech AI relevance without evidence.",
                    "reject_reason": None,
                }
            )
            audit_store = LLMRunStore(Path(tmp) / "llm-runs")
            agent = RelevanceFilterAgent(
                config=RelevanceFilterConfig(TEST_OPENAI_KEY, model="gpt-test", confidence_threshold=0.7),
                client=client,
            )

            with self.assertRaisesRegex(RelevanceFilterResponseError, "matched_evidence"):
                agent.classify(
                    payload(),
                    run_id="run-1",
                    item_id="article-7",
                    audit_store=audit_store,
                )

            artifact_path = Path(tmp) / "llm-runs" / "run-1" / "relevance_filter" / "article-7.json"
            artifact = json.loads(artifact_path.read_text(encoding="utf-8"))

        self.assertEqual(client.response, artifact["raw_response"])
        self.assertIsNone(artifact["normalized_output"])
        self.assertFalse(artifact["validation"]["ok"])
        self.assertIn("matched_evidence", artifact["validation"]["errors"][0])
        self.assertEqual("RelevanceFilterResponseError", artifact["validation"]["error_type"])

    def test_rejects_response_missing_fixed_decision_field(self) -> None:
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

        with self.assertRaisesRegex(RelevanceFilterResponseError, "decision"):
            agent.classify(payload())

    def test_rejects_unknown_fixed_decision_value(self) -> None:
        client = FakeRelevanceClient(
            {
                "decision": "maybe",
                "confidence": 0.91,
                "reason": "Article discusses generic AI.",
                "matched_evidence": [],
                "topic_scope": "out_of_scope",
                "reject_reason": None,
            }
        )
        agent = RelevanceFilterAgent(
            config=RelevanceFilterConfig(TEST_OPENAI_KEY, model="gpt-test", confidence_threshold=0.7),
            client=client,
        )

        with self.assertRaisesRegex(RelevanceFilterResponseError, "decision"):
            agent.classify(payload())

    def test_rejects_confidence_outside_unit_interval(self) -> None:
        client = FakeRelevanceClient(
            {
                "decision": "accept",
                "topic_scope": "speech_ai",
                "confidence": 1.2,
                "reason": "Article discusses speech model latency.",
                "matched_evidence": ["speech model latency"],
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
                    '{"decision": "reject", "confidence": 0.1, '
                    '"reason": "Out of scope.", "reject_reason": "generic_ai", '
                    '"topic_scope": "out_of_scope", '
                    '"matched_evidence": []}'
                )
            },
        )
        client = OpenAIRelevanceClient(api_key=TEST_OPENAI_KEY, retry_delay_seconds=0.0)

        with patch("crawling_agent.relevance.filter.httpx.post", side_effect=[transient_failure, success]) as post:
            result = client.classify(model="gpt-test", prompt="prompt", payload={"title": "Generic AI"})

        self.assertEqual(2, post.call_count)
        self.assertEqual("reject", result["decision"])
        self.assertEqual("generic_ai", result["reject_reason"])

    def test_keyword_filter_can_be_explicitly_used_without_openai_key_for_local_dev(self) -> None:
        agent = KeywordRelevanceFilterAgent()

        decision = agent.classify(
            payload(
                content_text=(
                    "Deepgram released an audio AI update for voice agents, "
                    "speech recognition, and realtime transcription workflows."
                )
            )
        )

        self.assertTrue(decision.is_relevant)
        self.assertEqual("speech_ai", decision.topic)
        self.assertEqual("primary_relevant", decision.relevance_level)
        self.assertGreaterEqual(decision.confidence, 0.7)
        self.assertTrue(decision.matched_evidence)

    def test_keyword_eval_set_accepts_voice_scope_and_rejects_generic_ai(self) -> None:
        agent = KeywordRelevanceFilterAgent()
        cases = [
            (
                payload(
                    1,
                    title="Speech recognition model improves ASR accuracy",
                    content_text="The product improves ASR, speech recognition, and transcription for calls.",
                ),
                True,
            ),
            (
                payload(
                    2,
                    title="Voice agent handles phone conversations",
                    content_text="The voice agent can answer customer phone calls using audio AI.",
                ),
                True,
            ),
            (
                payload(
                    3,
                    title="New generic LLM coding assistant",
                    content_text="The model helps developers write code and call tools in agent workflows.",
                ),
                False,
            ),
            (
                payload(
                    4,
                    title="Cloud revenue rises this quarter",
                    content_text="The company reported revenue growth for infrastructure services.",
                ),
                False,
            ),
        ]

        decisions = [agent.classify(case_payload) for case_payload, _expected in cases]

        self.assertEqual([expected for _payload, expected in cases], [decision.is_relevant for decision in decisions])
        self.assertEqual("generic_ai_without_voice_scope", decisions[2].reject_reason)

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
