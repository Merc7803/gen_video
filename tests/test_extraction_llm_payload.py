from __future__ import annotations

import unittest
from datetime import datetime, timezone

from crawling_agent.extraction.llm_payload import build_llm_relevance_payload, build_llm_relevance_payloads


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
