from __future__ import annotations

import json
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "script-draft.schema.json"


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def valid_script_draft() -> dict[str, Any]:
    citations = [
        {
            "url": "https://example.com/speech-ai-news",
            "source_id": "example-source",
            "title": "Speech AI update",
            "published_at": "2026-06-04T03:00:00+00:00",
        }
    ]
    return {
        "schema_version": "1",
        "script_id": "script_20260604_mvp",
        "language": "vi",
        "target_duration_sec": 75,
        "hook": "Ba tin AI giọng nói và hội thoại đáng chú ý hôm nay.",
        "sections": [
            {
                "section_id": "section_1",
                "story_id": "story_1",
                "headline": "Speech AI có bản cập nhật mới",
                "narration": "Một nguồn chính thức vừa công bố cập nhật mới cho speech AI.",
                "claims_ref": ["claim_1"],
                "citations": citations,
            },
            {
                "section_id": "section_2",
                "story_id": "story_2",
                "headline": "Voice assistant cải thiện hội thoại",
                "narration": "Bản cập nhật tập trung vào trải nghiệm hội thoại tự nhiên hơn.",
                "claims_ref": ["claim_1"],
                "citations": citations,
            },
            {
                "section_id": "section_3",
                "story_id": "story_3",
                "headline": "Realtime audio tiếp tục là điểm nóng",
                "narration": "Các sản phẩm realtime audio đang được chú ý trong nhóm công cụ AI.",
                "claims_ref": ["claim_1"],
                "citations": citations,
            },
        ],
        "closing": "Theo dõi để cập nhật nhanh các tin AI đáng chú ý mỗi ngày.",
        "source_links": ["https://example.com/speech-ai-news"],
        "claim_mappings": [
            {
                "claim_id": "claim_1",
                "fact_id": "fact_1",
                "citation_ids": ["citation_1"],
            }
        ],
    }


class ScriptDraftSchemaTests(unittest.TestCase):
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
            "urn:gen-video:schemas:v1:script-draft",
            self.schema["$id"],
        )
        self.assertFalse(self.schema["additionalProperties"])

    def test_accepts_valid_mvp_script_draft(self) -> None:
        self.assert_valid(valid_script_draft())

    def test_rejects_section_without_citations(self) -> None:
        payload = valid_script_draft()
        del payload["sections"][0]["citations"]

        self.assert_invalid(payload)

    def test_rejects_duration_outside_mvp_range(self) -> None:
        for duration in (59, 121):
            with self.subTest(duration=duration):
                payload = valid_script_draft()
                payload["target_duration_sec"] = duration

                self.assert_invalid(payload)

    def test_rejects_missing_schema_version(self) -> None:
        payload = valid_script_draft()
        del payload["schema_version"]

        self.assert_invalid(payload)

    def test_rejects_unknown_property(self) -> None:
        payload = valid_script_draft()
        payload["review_status"] = "approved"

        self.assert_invalid(payload)

    def test_rejects_empty_claims_ref_or_citations(self) -> None:
        for field in ("claims_ref", "citations"):
            with self.subTest(field=field):
                payload = valid_script_draft()
                payload["sections"][0][field] = []

                self.assert_invalid(payload)

    def test_allows_published_at_to_be_omitted_from_citation(self) -> None:
        payload = deepcopy(valid_script_draft())
        del payload["sections"][0]["citations"][0]["published_at"]

        self.assert_valid(payload)


if __name__ == "__main__":
    unittest.main()
