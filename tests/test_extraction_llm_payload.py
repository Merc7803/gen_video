from __future__ import annotations

import unittest
from datetime import datetime, timezone

from crawling_agent.extraction.llm_payload import ArticleLLMReviewPayload, build_llm_relevance_payload, build_llm_relevance_payloads


class ExtractionLLMPayloadTests(unittest.TestCase):
    def test_builds_compact_payload_from_extracted_article(self) -> None:
        article = {
            "id": 7,
            "title": "OpenAI improves speech model latency",
            "summary": "New speech model update focuses on responsiveness.",
            "source_id": "openai-news",
            "url": "https://openai.com/news/speech",
            "published_at": datetime(2026, 6, 4, 8, 0, tzinfo=timezone.utc).isoformat(),
            "content_text": "The article explains lower latency for speech AI systems.",
            "raw_metadata": {"html": "<html>raw</html>", "debug": "do not send"},
        }

        payload = build_llm_relevance_payload(article)

        self.assertIsNotNone(payload)
        self.assertEqual(
            {
                "article_id": 7,
                "title": "OpenAI improves speech model latency",
                "summary": "New speech model update focuses on responsiveness.",
                "source_id": "openai-news",
                "url": "https://openai.com/news/speech",
                "published_at": "2026-06-04T08:00:00+00:00",
                "content_text": "The article explains lower latency for speech AI systems.",
            },
            payload.to_dict(),
        )

    def test_builds_full_article_review_payload_for_llm_gate(self) -> None:
        article = {
            "id": 12,
            "title": "Voice agents get faster response times",
            "summary": "The release focuses on lower latency for voice agents.",
            "source_id": "openai-news",
            "url": "https://openai.com/news/voice-agents",
            "canonical_url": "https://openai.com/news/voice-agents",
            "published_at": "2026-06-04T08:00:00+00:00",
            "language": "en",
            "author": "OpenAI",
            "content_text": "Voice agents now respond faster.\n\nThe update improves speech recognition and TTS latency.",
            "raw_metadata": {
                "top_image_url": "https://openai.com/image.png",
                "raw_payload_ref": "object://raw/openai-news/feed.xml",
                "debug": "do not send",
            },
        }

        payload = build_llm_relevance_payload(article)

        self.assertIsInstance(payload, ArticleLLMReviewPayload)
        self.assertEqual(
            {
                "article_id": 12,
                "source_id": "openai-news",
                "url": "https://openai.com/news/voice-agents",
                "canonical_url": "https://openai.com/news/voice-agents",
                "title": "Voice agents get faster response times",
                "summary": "The release focuses on lower latency for voice agents.",
                "published_at": "2026-06-04T08:00:00+00:00",
                "language": "en",
                "author": "OpenAI",
                "full_text": "Voice agents now respond faster.\n\nThe update improves speech recognition and TTS latency.",
                "metadata": {"top_image_url": "https://openai.com/image.png"},
                "raw_payload_ref": "object://raw/openai-news/feed.xml",
            },
            payload.to_dict(),
        )

    def test_limits_content_text_for_llm_cost_control(self) -> None:
        article = {
            "id": 8,
            "title": "Conversational AI update",
            "source_id": "voicebot-ai",
            "url": "https://example.com/conversation",
            "published_at": None,
            "content_text": "a" * 12,
        }

        payload = build_llm_relevance_payload(article, content_text_limit=5)

        self.assertIsNotNone(payload)
        self.assertEqual("aaaaa", payload.content_text)

    def test_structured_truncation_keeps_topic_relevant_late_snippet(self) -> None:
        article = {
            "id": 13,
            "title": "Long product update",
            "source_id": "openai-news",
            "url": "https://example.com/long",
            "published_at": None,
            "content_text": (
                "This opening is generic enterprise platform background. " * 20
                + "The important section says the release improves voice agents and TTS latency for users."
            ),
        }

        payload = build_llm_relevance_payload(article, content_text_limit=220)

        self.assertIsNotNone(payload)
        self.assertIn("generic enterprise platform background", payload.content_text)
        self.assertIn("voice agents and TTS latency", payload.content_text)

    def test_skips_article_without_extracted_content_text(self) -> None:
        article = {
            "id": 9,
            "title": "Missing extraction",
            "source_id": "openai-news",
            "url": "https://example.com/missing",
            "published_at": None,
            "content_text": "   ",
        }

        self.assertIsNone(build_llm_relevance_payload(article))

    def test_batch_builder_skips_invalid_articles(self) -> None:
        articles = [
            {
                "id": 10,
                "title": "Speech AI story",
                "source_id": "openai-news",
                "url": "https://example.com/speech",
                "published_at": None,
                "content_text": "speech AI content",
            },
            {
                "id": 11,
                "title": "No text",
                "source_id": "openai-news",
                "url": "https://example.com/no-text",
                "published_at": None,
                "content_text": None,
            },
        ]

        payloads = build_llm_relevance_payloads(articles)

        self.assertEqual([10], [payload.article_id for payload in payloads])


if __name__ == "__main__":
    unittest.main()
