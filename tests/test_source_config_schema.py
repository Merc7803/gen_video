from __future__ import annotations

import json
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "source-config.schema.json"


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def valid_source_config() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "source_id": "openai-news",
        "name": "OpenAI News",
        "url": "https://openai.com/news/rss.xml",
        "discovery_method": "rss",
        "language": "en",
        "topics": ["speech_ai", "conversational_ai"],
        "tier": "official",
        "evidence_policy": "claim_source",
        "status": "active",
        "notes": "Feed rộng; lọc audio, speech, realtime và voice agent.",
    }


class SourceConfigSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = load_schema()
        cls.validator = Draft202012Validator(
            cls.schema,
            format_checker=FormatChecker(),
        )

    def assert_valid(self, payload: dict[str, Any]) -> None:
        errors = list(self.validator.iter_errors(payload))
        self.assertEqual([], errors)

    def assert_invalid(self, payload: dict[str, Any]) -> None:
        errors = list(self.validator.iter_errors(payload))
        self.assertTrue(errors)

    def test_schema_uses_draft_2020_12_and_versioned_id(self) -> None:
        self.assertEqual(
            "https://json-schema.org/draft/2020-12/schema",
            self.schema["$schema"],
        )
        self.assertEqual(
            "urn:gen-video:schemas:v1:source-config",
            self.schema["$id"],
        )
        self.assertFalse(self.schema["additionalProperties"])

    def test_accepts_valid_rss_source(self) -> None:
        self.assert_valid(valid_source_config())

    def test_accepts_mvp_ingestion_control_metadata(self) -> None:
        payload = valid_source_config()
        payload.update(
            {
                "priority": "high",
                "noise_profile": "focused_voice_ai",
                "mvp_enabled": True,
                "disabled_reason": "ready_for_mvp",
            }
        )

        self.assert_valid(payload)

    def test_accepts_stale_feed_noise_profile(self) -> None:
        payload = valid_source_config()
        payload["noise_profile"] = "stale_feed"

        self.assert_valid(payload)

    def test_rejects_missing_required_field(self) -> None:
        payload = valid_source_config()
        del payload["tier"]

        self.assert_invalid(payload)

    def test_rejects_wrong_schema_version(self) -> None:
        payload = valid_source_config()
        payload["schema_version"] = "2"

        self.assert_invalid(payload)

    def test_rejects_non_https_or_relative_url(self) -> None:
        for url in ("http://example.com/feed.xml", "/feed.xml", "not-a-url"):
            with self.subTest(url=url):
                payload = valid_source_config()
                payload["url"] = url

                self.assert_invalid(payload)

    def test_rejects_source_id_that_is_not_kebab_case(self) -> None:
        for source_id in ("OpenAI-News", "openai_news", "-openai-news"):
            with self.subTest(source_id=source_id):
                payload = valid_source_config()
                payload["source_id"] = source_id

                self.assert_invalid(payload)

    def test_rejects_empty_duplicate_or_unknown_topics(self) -> None:
        for topics in ([], ["speech_ai", "speech_ai"], ["general_ai"]):
            with self.subTest(topics=topics):
                payload = valid_source_config()
                payload["topics"] = topics

                self.assert_invalid(payload)

    def test_rejects_unknown_enum_values(self) -> None:
        invalid_values = {
            "discovery_method": "sitemap",
            "language": "fr",
            "tier": "social_media",
            "evidence_policy": "trust_everything",
            "status": "degraded",
            "priority": "urgent",
            "noise_profile": "unknown_noise",
        }
        for field, value in invalid_values.items():
            with self.subTest(field=field):
                payload = valid_source_config()
                payload[field] = value

                self.assert_invalid(payload)

    def test_rejects_unknown_property(self) -> None:
        payload = valid_source_config()
        payload["timeout_seconds"] = 10

        self.assert_invalid(payload)

    def test_enforces_name_and_notes_length_limits(self) -> None:
        payload = valid_source_config()
        payload["name"] = "n" * 121
        self.assert_invalid(payload)

        payload = valid_source_config()
        payload["notes"] = "n" * 501
        self.assert_invalid(payload)

    def test_allows_notes_to_be_omitted(self) -> None:
        payload = deepcopy(valid_source_config())
        del payload["notes"]

        self.assert_valid(payload)


if __name__ == "__main__":
    unittest.main()
