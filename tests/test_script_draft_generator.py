from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from crawling_agent.storage import Repository, connect, initialize_database


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "script-draft.schema.json"
MVP_V4_SECTION_TYPES = [
    "hook",
    "context",
    "deep_explanation",
    "new_point",
    "real_world_impact",
    "closing",
]


def stable_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return f"sha256:{hashlib.sha256(payload.encode('utf-8')).hexdigest()}"


def story_brief_fact(fact_id: str, text: str, evidence_type: str = "source_fact") -> dict[str, Any]:
    return {
        "fact_id": fact_id,
        "text": text,
        "evidence_type": evidence_type,
        "citations": ["citation_1"],
        "confidence": 0.95,
    }


def mvp_v4_ranked_story_payload() -> dict[str, Any]:
    return {
        "stories": [
            {
                "article_id": 42,
                "rank": 1,
                "title": "Aura-2 improves voice agent latency",
                "summary": "Aura-2 targets faster spoken conversations.",
                "content_text": (
                    "Deepgram introduced Aura-2 for realtime voice agents. "
                    "The article says Aura-2 reduces endpointing latency to 300 milliseconds. "
                    "It supports conversational applications that need faster turn taking."
                ),
                "url": "https://example.com/aura-2",
                "source_id": "voice-ai-news",
                "published_at": "2026-06-09T08:00:00+00:00",
                "matched_evidence": ["Aura-2 reduces endpointing latency to 300 milliseconds."],
                "claims": [
                    {
                        "claim_id": "claim_1",
                        "text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
                        "citations": [
                            {
                                "url": "https://example.com/aura-2",
                                "source_id": "voice-ai-news",
                                "title": "Aura-2 improves voice agent latency",
                                "published_at": "2026-06-09T08:00:00+00:00",
                            }
                        ],
                    }
                ],
            }
        ]
    }


def mvp_v4_story_brief_payload() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "story_brief_id": "story_42_brief",
        "article_id": 42,
        "title": "Aura-2 improves voice agent latency",
        "source_id": "voice-ai-news",
        "source_url": "https://example.com/aura-2",
        "published_at": "2026-06-09T08:00:00+00:00",
        "main_event": story_brief_fact("fact_1", "Deepgram introduced Aura-2 for realtime voice agents."),
        "context": [
            story_brief_fact(
                "fact_2",
                "Faster turn taking matters for spoken conversational applications.",
                "supported_interpretation",
            )
        ],
        "what_is_new": [
            story_brief_fact("fact_3", "Aura-2 reduces endpointing latency to 300 milliseconds.")
        ],
        "important_details": [
            story_brief_fact("fact_4", "Aura-2 is intended for realtime voice agents.")
        ],
        "numbers": [
            story_brief_fact("fact_5", "The stated endpointing latency is 300 milliseconds.")
        ],
        "entities": [story_brief_fact("fact_6", "Deepgram introduced Aura-2.")],
        "impacts": [
            story_brief_fact(
                "fact_7",
                "The lower latency can support faster spoken turn taking.",
                "supported_interpretation",
            )
        ],
        "risks": [],
        "evidence_gaps": [
            {
                "text": "The article does not provide an independent latency benchmark.",
                "reason": "missing_direct_evidence",
                "related_chunk_ids": ["chunk_1"],
            }
        ],
        "citations": [
            {
                "citation_id": "citation_1",
                "url": "https://example.com/aura-2",
                "content_chunk_id": "chunk_1",
                "evidence_text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
            }
        ],
        "validation": {"status": "valid", "retry_count": 0},
    }


def mvp_v4_grounding_report_payload(story_brief: dict[str, Any], ranked_stories: dict[str, Any]) -> dict[str, Any]:
    fact_ids = [
        "fact_1",
        "fact_2",
        "fact_3",
        "fact_4",
        "fact_5",
        "fact_6",
        "fact_7",
    ]
    return {
        "schema_version": 1,
        "grounding_report_id": "grounding-story_42_brief",
        "story_brief_id": story_brief["story_brief_id"],
        "story_brief_hash": stable_hash(story_brief),
        "source_article_hash": stable_hash(ranked_stories["stories"][0]),
        "status": "valid",
        "attempt": 0,
        "batch_size": len(fact_ids),
        "results": [
            {
                "fact_id": fact_id,
                "citation_id": "citation_1",
                "decision": "supported",
                "confidence": 0.95,
                "reason": "The citation supports the fact.",
            }
            for fact_id in fact_ids
        ],
        "validation": {
            "schema_valid": True,
            "references_valid": True,
            "all_pairs_supported": True,
        },
    }


class ScriptDraftGeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema, format_checker=FormatChecker())

    def assert_valid_script_draft(self, payload: dict[str, Any]) -> None:
        errors = list(self.validator.iter_errors(payload))
        self.assertEqual([], errors)

    def test_generates_script_draft_from_ranked_stories_with_citations(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft.mjs"
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertEqual(
            "node scripts/generate-script-draft.mjs",
            package_json["scripts"]["mvp:generate-script"],
        )
        self.assertTrue(generator_script.is_file())
        self.assertIn(
            '- [x] Tạo generator `ScriptDraft` từ `data/ranked-stories/latest.json`',
            readme,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            output_path = Path(temp_dir) / "script-draft.json"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 5,
                                "title": "Travelers deploys AI-powered claims countrywide with OpenAI",
                                "url": " https://openai.com/index/ travelers ",
                                "source_id": "openai-news",
                                "scores": {"relevance": 0.94},
                                "reasons": ["matches speech/conversational AI keywords"],
                            },
                            {
                                "article_id": 1194,
                                "title": "Adding MCP Tools to Reachy Mini",
                                "url": "https://huggingface.co/blog/adding-mcp-tools-to-reachy-mini",
                                "source_id": "hugging-face-blog",
                                "scores": {"relevance": 0.94},
                                "reasons": ["matches speech/conversational AI keywords"],
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_script_draft(payload)
        self.assertEqual("1", payload["schema_version"])
        self.assertEqual("vi", payload["language"])
        self.assertEqual(60, payload["target_duration_sec"])
        self.assertEqual(2, len(payload["sections"]))
        self.assertIn("Tin thứ 1", payload["sections"][0]["narration"])
        self.assertIn("Tin thứ 2", payload["sections"][1]["narration"])
        self.assertEqual(
            "https://openai.com/index/travelers",
            payload["sections"][0]["citations"][0]["url"],
        )
        self.assertEqual(
            [
                "https://openai.com/index/travelers",
                "https://huggingface.co/blog/adding-mcp-tools-to-reachy-mini",
            ],
            payload["source_links"],
        )

    def test_generator_fails_when_no_ranked_story_has_a_valid_citation(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            output_path = Path(temp_dir) / "script-draft.json"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 1,
                                "title": "Broken source",
                                "url": "not a url",
                                "source_id": "broken-source",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("No valid ranked stories", result.stderr)

    def test_llm_script_writer_generates_schema_valid_script_from_source_locked_response(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertEqual(
            "node scripts/generate-script-draft-llm.mjs",
            package_json["scripts"]["mvp:v2:generate-script"],
        )
        self.assertTrue(generator_script.is_file())
        self.assertIn("- [x] Thiết kế prompt tạo `ScriptDraft` từ `data/ranked-stories/latest.json`", readme)
        self.assertIn("- [x] Lưu output vào `data/script-drafts/latest.json`", readme)

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Voice AI model improves realtime transcription",
                                "summary": "A speech model update focuses on realtime transcription.",
                                "content_text": "The article says the model improves realtime transcription for voice AI.",
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "published_at": "2026-06-04T08:00:00+00:00",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "The model improves realtime transcription for voice AI.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/voice-ai",
                                                "source_id": "voice-ai-news",
                                                "title": "Voice AI model improves realtime transcription",
                                                "published_at": "2026-06-04T08:00:00+00:00",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            response_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1",
                        "script_id": "script_mvp_v2_latest",
                        "language": "vi",
                        "target_duration_sec": 60,
                        "hook": "Một cập nhật đáng chú ý về AI giọng nói hôm nay.",
                        "sections": [
                            {
                                "section_id": "section_1",
                                "story_id": "story_42",
                                "headline": "Voice AI cải thiện transcription realtime",
                                "narration": "Bản tin đầu tiên nói về một mô hình voice AI cải thiện transcription realtime.",
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/voice-ai",
                                        "source_id": "voice-ai-news",
                                        "title": "Voice AI model improves realtime transcription",
                                        "published_at": "2026-06-04T08:00:00+00:00",
                                    }
                                ],
                            }
                        ],
                        "closing": "Đó là điểm chính của bản tin AI giọng nói hôm nay.",
                        "source_links": ["https://example.com/voice-ai"],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_script_draft(payload)
        self.assertEqual("Bản tin đầu tiên nói về một mô hình voice AI cải thiện transcription realtime.", payload["sections"][0]["narration"])
        self.assertEqual(["story_42_claim_1"], payload["sections"][0]["claims_ref"])

    def test_llm_script_writer_records_llm_run_artifact(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            llm_run_root = Path(temp_dir) / "llm-runs"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Voice AI model improves realtime transcription",
                                "summary": "A speech model update focuses on realtime transcription.",
                                "content_text": "The article says the model improves realtime transcription for voice AI.",
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "published_at": "2026-06-04T08:00:00+00:00",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "The model improves realtime transcription for voice AI.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/voice-ai",
                                                "source_id": "voice-ai-news",
                                                "title": "Voice AI model improves realtime transcription",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            response_payload = {
                "schema_version": "1",
                "script_id": "script_mvp_v2_latest",
                "language": "vi",
                "target_duration_sec": 60,
                "hook": "Một cập nhật về AI giọng nói.",
                "sections": [
                    {
                        "section_id": "section_1",
                        "story_id": "story_42",
                        "headline": "Voice AI",
                        "narration": "Bài viết nói về mô hình cải thiện transcription realtime.",
                        "claims_ref": ["story_42_claim_1"],
                        "citations": [
                            {
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "title": "Voice AI model improves realtime transcription",
                            }
                        ],
                    }
                ],
                "closing": "Đó là điểm chính hôm nay.",
                "source_links": ["https://example.com/voice-ai"],
            }
            response_path.write_text(json.dumps(response_payload), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                    "--llm-run-root",
                    str(llm_run_root),
                    "--llm-run-id",
                    "run-1",
                    "--llm-item-id",
                    "story-42",
                    "--model",
                    "gpt-test",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            artifact = json.loads(
                (llm_run_root / "run-1" / "script_writer" / "story-42.json").read_text(encoding="utf-8")
            )

        self.assertEqual("script_writer", artifact["agent"])
        self.assertEqual("gpt-test", artifact["model"])
        self.assertEqual(response_payload, artifact["raw_response"])
        self.assertEqual("Voice AI model improves realtime transcription", artifact["prompt_input"]["stories"][0]["title"])
        self.assertEqual({"ok": True, "errors": []}, artifact["validation"])

    def test_llm_script_writer_records_database_manifest_when_database_is_provided(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "test.sqlite3"
            initialize_database(db_path)
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            llm_run_root = Path(temp_dir) / "llm-runs"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Voice AI model improves realtime transcription",
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "The model improves realtime transcription.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/voice-ai",
                                                "source_id": "voice-ai-news",
                                                "title": "Voice AI model improves realtime transcription",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            response_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1",
                        "script_id": "script_mvp_v2_latest",
                        "language": "vi",
                        "target_duration_sec": 60,
                        "hook": "Tin mới.",
                        "sections": [
                            {
                                "section_id": "section_1",
                                "story_id": "story_42",
                                "headline": "Voice AI",
                                "narration": "Bài viết nói về voice AI và transcription realtime.",
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/voice-ai",
                                        "source_id": "voice-ai-news",
                                        "title": "Voice AI model improves realtime transcription",
                                    }
                                ],
                            }
                        ],
                        "closing": "Hết.",
                        "source_links": ["https://example.com/voice-ai"],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                    "--llm-run-root",
                    str(llm_run_root),
                    "--llm-run-id",
                    "run-db",
                    "--llm-item-id",
                    "story-42",
                    "--database",
                    str(db_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            with connect(db_path) as connection:
                latest = Repository(connection).get_latest_llm_run()

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIsNotNone(latest)
        assert latest is not None
        self.assertEqual("run-db", latest["run_id"])
        self.assertEqual("script_writer", latest["agent"])
        self.assertEqual("story-42", latest["item_id"])
        self.assertTrue(latest["validation_ok"])

    def test_llm_script_writer_records_failure_artifact_when_validation_fails(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            llm_run_root = Path(temp_dir) / "llm-runs"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Voice AI model improves realtime transcription",
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "The model improves realtime transcription.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/voice-ai",
                                                "source_id": "voice-ai-news",
                                                "title": "Voice AI model improves realtime transcription",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            response_payload = {
                "schema_version": "1",
                "script_id": "script_mvp_v2_latest",
                "language": "vi",
                "target_duration_sec": 60,
                "hook": "Tin mới.",
                "sections": [],
                "closing": "Hết.",
                "source_links": ["https://example.com/voice-ai"],
            }
            response_path.write_text(json.dumps(response_payload), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                    "--llm-run-root",
                    str(llm_run_root),
                    "--llm-run-id",
                    "run-fail",
                    "--llm-item-id",
                    "story-42",
                    "--model",
                    "gpt-test",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            artifact = json.loads(
                (llm_run_root / "run-fail" / "script_writer" / "story-42.json").read_text(encoding="utf-8")
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("ScriptDraft validation failed", result.stderr)
        self.assertEqual(response_payload, artifact["raw_response"])
        self.assertIsNotNone(artifact["normalized_output"])
        self.assertEqual([], artifact["normalized_output"]["sections"])
        self.assertFalse(artifact["validation"]["ok"])
        self.assertIn("at least one section", "; ".join(artifact["validation"]["errors"]))

    def test_llm_script_writer_rejects_script_with_citation_not_in_ranked_story_input(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Voice AI model improves realtime transcription",
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "The model improves realtime transcription.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/voice-ai",
                                                "source_id": "voice-ai-news",
                                                "title": "Voice AI model improves realtime transcription",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            response_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1",
                        "script_id": "script_mvp_v2_latest",
                        "language": "vi",
                        "target_duration_sec": 60,
                        "hook": "Tin mới.",
                        "sections": [
                            {
                                "section_id": "section_1",
                                "story_id": "story_42",
                                "headline": "Voice AI",
                                "narration": "Một claim không được nguồn gốc hỗ trợ.",
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/invented",
                                        "source_id": "voice-ai-news",
                                        "title": "Invented source",
                                    }
                                ],
                            }
                        ],
                        "closing": "Hết.",
                        "source_links": ["https://example.com/invented"],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("not present in ranked story input", result.stderr)

    def test_llm_script_writer_accepts_common_script_draft_response_wrapper(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Voice AI model improves realtime transcription",
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "The model improves realtime transcription.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/voice-ai",
                                                "source_id": "voice-ai-news",
                                                "title": "Voice AI model improves realtime transcription",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            response_path.write_text(
                json.dumps(
                    {
                        "script_draft": {
                            "schema_version": "1",
                            "script_id": "script_mvp_v2_latest",
                            "language": "vi",
                            "target_duration_sec": 60,
                            "hook": "Một cập nhật về AI giọng nói.",
                            "sections": [
                                {
                                    "section_id": "section_1",
                                    "story_id": "story_42",
                                    "headline": "Voice AI",
                                    "narration": "Bài viết nói về mô hình cải thiện transcription realtime.",
                                    "claims_ref": ["story_42_claim_1"],
                                    "citations": [
                                        {
                                            "url": "https://example.com/voice-ai",
                                            "source_id": "voice-ai-news",
                                            "title": "Voice AI model improves realtime transcription",
                                        }
                                    ],
                                }
                            ],
                            "closing": "Đó là điểm chính hôm nay.",
                            "source_links": ["https://example.com/voice-ai"],
                        }
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_script_draft(payload)
        self.assertEqual("script_mvp_v2_latest", payload["script_id"])

    def test_llm_script_writer_repairs_common_section_and_source_link_shape(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Voice AI model improves realtime transcription",
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "The model improves realtime transcription.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/voice-ai",
                                                "source_id": "voice-ai-news",
                                                "title": "Voice AI model improves realtime transcription",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            response_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "script_id": "script_mvp_v2_latest",
                        "language": "vi",
                        "target_duration_sec": 60,
                        "hook": "Một cập nhật về AI giọng nói.",
                        "sections": [
                            {
                                "headline": "Voice AI",
                                "narration": "Bài viết nói về mô hình cải thiện transcription realtime.",
                            }
                        ],
                        "closing": "Đó là điểm chính hôm nay.",
                        "source_links": [
                            {
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "title": "Voice AI model improves realtime transcription",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_script_draft(payload)
        self.assertEqual("1", payload["schema_version"])
        self.assertEqual("section_1", payload["sections"][0]["section_id"])
        self.assertEqual(["story_42_claim_1"], payload["sections"][0]["claims_ref"])
        self.assertEqual("https://example.com/voice-ai", payload["sections"][0]["citations"][0]["url"])
        self.assertEqual(["https://example.com/voice-ai"], payload["source_links"])

    def test_llm_script_writer_enforces_required_video_structure(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Aura-2 improves voice agent latency",
                                "summary": "Aura-2 reduces voice agent latency.",
                                "content_text": (
                                    "The article says Aura-2 reduces endpointing latency to "
                                    "300 milliseconds for realtime voice agents."
                                ),
                                "url": "https://example.com/aura-2",
                                "source_id": "voice-ai-news",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/aura-2",
                                                "source_id": "voice-ai-news",
                                                "title": "Aura-2 improves voice agent latency",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            response_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1",
                        "script_id": "script_mvp_v2_latest",
                        "language": "vi",
                        "target_duration_sec": 60,
                        "hook": "Aura-2 co diem moi cho voice agent.",
                        "sections": [
                            {
                                "section_type": "hook",
                                "section_id": "section_1",
                                "story_id": "story_42",
                                "headline": "Hook",
                                "narration": "Aura-2 dang nham toi voice agent realtime.",
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/aura-2",
                                        "source_id": "voice-ai-news",
                                        "title": "Aura-2 improves voice agent latency",
                                    }
                                ],
                            },
                            {
                                "section_type": "context",
                                "section_id": "section_2",
                                "story_id": "story_42",
                                "headline": "Boi canh",
                                "narration": "Bai viet noi ve Aura-2 trong voice agent realtime.",
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/aura-2",
                                        "source_id": "voice-ai-news",
                                        "title": "Aura-2 improves voice agent latency",
                                    }
                                ],
                            },
                            {
                                "section_type": "new_point",
                                "section_id": "section_3",
                                "story_id": "story_42",
                                "headline": "Diem moi",
                                "narration": "Diem moi la endpointing latency giam xuong 300 milliseconds.",
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/aura-2",
                                        "source_id": "voice-ai-news",
                                        "title": "Aura-2 improves voice agent latency",
                                    }
                                ],
                            },
                            {
                                "section_type": "why_it_matters",
                                "section_id": "section_4",
                                "story_id": "story_42",
                                "headline": "Dang chu y",
                                "narration": "Chi tiet 300 milliseconds quan trong voi hoi thoai bang giong noi.",
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/aura-2",
                                        "source_id": "voice-ai-news",
                                        "title": "Aura-2 improves voice agent latency",
                                    }
                                ],
                            },
                            {
                                "section_type": "closing",
                                "section_id": "section_5",
                                "story_id": "story_42",
                                "headline": "Ket",
                                "narration": "Tom lai, Aura-2 tap trung vao endpointing latency cua voice agent.",
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/aura-2",
                                        "source_id": "voice-ai-news",
                                        "title": "Aura-2 improves voice agent latency",
                                    }
                                ],
                            },
                        ],
                        "closing": "Do la diem chinh ve Aura-2.",
                        "source_links": ["https://example.com/aura-2"],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_script_draft(payload)
        self.assertEqual(
            ["hook", "context", "new_point", "why_it_matters", "closing"],
            [section["section_type"] for section in payload["sections"]],
        )

    def test_llm_script_writer_rejects_generic_script_when_source_has_specific_details(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Aura-2 improves voice agent latency",
                                "summary": "Aura-2 reduces voice agent latency.",
                                "content_text": (
                                    "The article says Aura-2 reduces endpointing latency to "
                                    "300 milliseconds for realtime voice agents."
                                ),
                                "url": "https://example.com/aura-2",
                                "source_id": "voice-ai-news",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/aura-2",
                                                "source_id": "voice-ai-news",
                                                "title": "Aura-2 improves voice agent latency",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            generic_section = {
                "section_id": "section_1",
                "story_id": "story_42",
                "headline": "Voice AI",
                "narration": "Bai viet cho thay AI giong noi dang phat trien va co nhieu diem dang chu y.",
                "claims_ref": ["story_42_claim_1"],
                "citations": [
                    {
                        "url": "https://example.com/aura-2",
                        "source_id": "voice-ai-news",
                        "title": "Aura-2 improves voice agent latency",
                    }
                ],
            }
            response_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1",
                        "script_id": "script_mvp_v2_latest",
                        "language": "vi",
                        "target_duration_sec": 60,
                        "hook": "Tin ve AI giong noi.",
                        "sections": [
                            {**generic_section, "section_type": "hook", "section_id": "section_1"},
                            {**generic_section, "section_type": "context", "section_id": "section_2"},
                            {**generic_section, "section_type": "new_point", "section_id": "section_3"},
                            {**generic_section, "section_type": "why_it_matters", "section_id": "section_4"},
                            {**generic_section, "section_type": "closing", "section_id": "section_5"},
                        ],
                        "closing": "Het.",
                        "source_links": ["https://example.com/aura-2"],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("too generic", result.stderr)

    def test_llm_script_writer_source_payload_uses_top_story_full_content_chunks(self) -> None:
        ranked_stories = {
            "stories": [
                {
                    "article_id": 10,
                    "title": "Lower ranked speech AI story",
                    "summary": "Lower score story.",
                    "content_text": "lower story content",
                    "url": "https://example.com/lower",
                    "source_id": "lower-source",
                    "total_score": 10,
                    "claims": [
                        {
                            "claim_id": "claim_1",
                            "text": "Lower story claim.",
                            "citations": [
                                {
                                    "url": "https://example.com/lower",
                                    "source_id": "lower-source",
                                    "title": "Lower ranked speech AI story",
                                }
                            ],
                        }
                    ],
                },
                {
                    "article_id": 99,
                    "title": "Top ranked voice AI story",
                    "summary": "Top score story.",
                    "content_text": "A" * 9000,
                    "url": "https://example.com/top",
                    "source_id": "top-source",
                    "total_score": 99,
                    "claims": [
                        {
                            "claim_id": "claim_1",
                            "text": "Top story claim.",
                            "citations": [
                                {
                                    "url": "https://example.com/top",
                                    "source_id": "top-source",
                                    "title": "Top ranked voice AI story",
                                }
                            ],
                        }
                    ],
                },
            ]
        }

        result = subprocess.run(
            [
                "node",
                "--input-type=module",
                "-e",
                (
                    "import {buildSourceLockedStories} from './scripts/generate-script-draft-llm.mjs';"
                    "const ranked = JSON.parse(process.argv[1]);"
                    "const payload = buildSourceLockedStories(ranked);"
                    "console.log(JSON.stringify(payload.stories));"
                ),
                json.dumps(ranked_stories),
            ],
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(0, result.returncode, result.stderr)
        stories = json.loads(result.stdout)

        self.assertEqual(1, len(stories))
        self.assertEqual("story_99", stories[0]["story_id"])
        self.assertEqual("Top ranked voice AI story", stories[0]["title"])
        self.assertNotIn("lower story content", json.dumps(stories))
        self.assertNotIn("content_text", stories[0])
        self.assertGreaterEqual(len(stories[0]["content_chunks"]), 3)
        self.assertEqual("chunk_1", stories[0]["content_chunks"][0]["chunk_id"])
        self.assertEqual(9000, sum(len(chunk["text"]) for chunk in stories[0]["content_chunks"]))

    def test_llm_script_writer_splits_long_narration_into_short_source_locked_sections(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            ranked_path = Path(temp_dir) / "ranked.json"
            response_path = Path(temp_dir) / "llm-response.json"
            output_path = Path(temp_dir) / "script-draft.json"
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Voice AI model improves realtime transcription",
                                "summary": "A speech model update focuses on realtime transcription.",
                                "content_text": "The article says the model improves realtime transcription for voice AI.",
                                "url": "https://example.com/voice-ai",
                                "source_id": "voice-ai-news",
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "The model improves realtime transcription for voice AI.",
                                        "citations": [
                                            {
                                                "url": "https://example.com/voice-ai",
                                                "source_id": "voice-ai-news",
                                                "title": "Voice AI model improves realtime transcription",
                                            }
                                        ],
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            response_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1",
                        "script_id": "script_mvp_v2_latest",
                        "language": "vi",
                        "target_duration_sec": 60,
                        "hook": "Một cập nhật đáng chú ý về AI giọng nói hôm nay.",
                        "sections": [
                            {
                                "section_id": "section_1",
                                "story_id": "story_42",
                                "headline": "Voice AI cải thiện transcription realtime",
                                "narration": (
                                    "Bài viết nói mô hình voice AI cải thiện transcription realtime. "
                                    "Cập nhật này tập trung vào trải nghiệm giọng nói. "
                                    "Nội dung được giới hạn theo nguồn bài viết."
                                ),
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [
                                    {
                                        "url": "https://example.com/voice-ai",
                                        "source_id": "voice-ai-news",
                                        "title": "Voice AI model improves realtime transcription",
                                    }
                                ],
                            }
                        ],
                        "closing": "Đó là điểm chính của bản tin AI giọng nói hôm nay.",
                        "source_links": ["https://example.com/voice-ai"],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_script_draft(payload)
        self.assertEqual(3, len(payload["sections"]))
        self.assertEqual(
            [
                "Bài viết nói mô hình voice AI cải thiện transcription realtime.",
                "Cập nhật này tập trung vào trải nghiệm giọng nói.",
                "Nội dung được giới hạn theo nguồn bài viết.",
            ],
            [section["narration"] for section in payload["sections"]],
        )
        self.assertEqual(["section_1_part_1", "section_1_part_2", "section_1_part_3"], [
            section["section_id"] for section in payload["sections"]
        ])
        self.assertTrue(all(section["claims_ref"] == ["story_42_claim_1"] for section in payload["sections"]))

    def test_llm_script_writer_v4_generates_90_to_120_second_storybrief_script(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"
        ranked_stories = mvp_v4_ranked_story_payload()
        story_brief = mvp_v4_story_brief_payload()
        grounding_report = mvp_v4_grounding_report_payload(story_brief, ranked_stories)
        source_citation = {
            "url": "https://example.com/aura-2",
            "source_id": "voice-ai-news",
            "title": "Aura-2 improves voice agent latency",
            "published_at": "2026-06-09T08:00:00+00:00",
        }
        section_types = [
            "hook",
            "context",
            "deep_explanation",
            "deep_explanation",
            "deep_explanation",
            "new_point",
            "new_point",
            "new_point",
            "real_world_impact",
            "real_world_impact",
            "real_world_impact",
            "closing",
            "closing",
            "closing",
            "closing",
        ]
        response_payload = {
            "schema_version": "1",
            "script_id": "script_mvp_v4_latest",
            "language": "vi",
            "target_duration_sec": 110,
            "hook": "Aura-2 dang day voice agent toi hoi thoai nhanh hon.",
            "sections": [
                {
                    "section_id": f"section_{index + 1}",
                    "story_id": "story_42",
                    "section_type": section_type,
                    "headline": "Aura-2 voice agent",
                    "narration": (
                        f"Aura-2 cua Deepgram gắn với voice agent và mốc 300 milliseconds ở beat {index + 1}."
                    ),
                    "claims_ref": [f"story_42_fact_{(index % 7) + 1}"],
                    "citations": [source_citation],
                }
                for index, section_type in enumerate(section_types)
            ],
            "closing": "Ket lai, Aura-2 dang nhan vao do tre cua voice agent.",
            "source_links": ["https://example.com/aura-2"],
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            story_brief_path = temp / "story-brief.json"
            grounding_report_path = temp / "grounding-report.json"
            response_path = temp / "llm-response.json"
            output_path = temp / "script-draft.json"
            ranked_path.write_text(json.dumps(ranked_stories), encoding="utf-8")
            story_brief_path.write_text(json.dumps(story_brief), encoding="utf-8")
            grounding_report_path.write_text(json.dumps(grounding_report), encoding="utf-8")
            response_path.write_text(json.dumps(response_payload), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--story-brief",
                    str(story_brief_path),
                    "--grounding-report",
                    str(grounding_report_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_script_draft(payload)
        self.assertGreaterEqual(payload["target_duration_sec"], 90)
        self.assertLessEqual(payload["target_duration_sec"], 120)
        self.assertGreaterEqual(len(payload["sections"]), 8)
        self.assertLessEqual(len(payload["sections"]), 22)
        self.assertEqual(MVP_V4_SECTION_TYPES, list(dict.fromkeys(section["section_type"] for section in payload["sections"])))
        self.assertTrue(all(section["claims_ref"] for section in payload["sections"]))
        self.assertTrue(all(section["citations"] for section in payload["sections"]))

    def test_llm_script_writer_v4_repairs_sparse_or_unordered_sections(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"
        ranked_stories = mvp_v4_ranked_story_payload()
        story_brief = mvp_v4_story_brief_payload()
        grounding_report = mvp_v4_grounding_report_payload(story_brief, ranked_stories)
        source_citation = {
            "url": "https://example.com/aura-2",
            "source_id": "voice-ai-news",
            "title": "Aura-2 improves voice agent latency",
            "published_at": "2026-06-09T08:00:00+00:00",
        }
        response_payload = {
            "schema_version": "1",
            "script_id": "script_mvp_v4_latest",
            "language": "vi",
            "target_duration_sec": 110,
            "hook": "Aura-2 dang day voice agent toi hoi thoai nhanh hon.",
            "sections": [
                {
                    "section_id": f"section_{index + 1}",
                    "story_id": "story_42",
                    "section_type": "context",
                    "headline": "Aura-2 voice agent",
                    "narration": (
                        "Aura-2 cua Deepgram gan voi voice agent realtime "
                        f"va moc 300 milliseconds o phan {index + 1}."
                    ),
                    "claims_ref": [f"story_42_fact_{(index % 7) + 1}"],
                    "citations": [source_citation],
                }
                for index in range(6)
            ],
            "closing": "Ket lai, Aura-2 dang nhan vao do tre cua voice agent.",
            "source_links": ["https://example.com/aura-2"],
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            story_brief_path = temp / "story-brief.json"
            grounding_report_path = temp / "grounding-report.json"
            response_path = temp / "llm-response.json"
            output_path = temp / "script-draft.json"
            ranked_path.write_text(json.dumps(ranked_stories), encoding="utf-8")
            story_brief_path.write_text(json.dumps(story_brief), encoding="utf-8")
            grounding_report_path.write_text(json.dumps(grounding_report), encoding="utf-8")
            response_path.write_text(json.dumps(response_payload), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--story-brief",
                    str(story_brief_path),
                    "--grounding-report",
                    str(grounding_report_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_script_draft(payload)
        self.assertEqual(8, len(payload["sections"]))
        self.assertEqual(
            MVP_V4_SECTION_TYPES,
            list(dict.fromkeys(section["section_type"] for section in payload["sections"])),
        )
        self.assertTrue(all(section["claims_ref"] for section in payload["sections"]))
        self.assertTrue(all(section["citations"] for section in payload["sections"]))

    def test_llm_script_writer_v4_keeps_evidence_sized_script_without_padding_to_scene_count(self) -> None:
        generator_script = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"
        ranked_stories = mvp_v4_ranked_story_payload()
        story_brief = mvp_v4_story_brief_payload()
        grounding_report = mvp_v4_grounding_report_payload(story_brief, ranked_stories)
        source_citation = {
            "url": "https://example.com/aura-2",
            "source_id": "voice-ai-news",
            "title": "Aura-2 improves voice agent latency",
            "published_at": "2026-06-09T08:00:00+00:00",
        }
        section_types = [
            "hook",
            "context",
            "deep_explanation",
            "deep_explanation",
            "new_point",
            "real_world_impact",
            "real_world_impact",
            "closing",
        ]
        response_payload = {
            "schema_version": "1",
            "script_id": "script_42dot_GleoAI",
            "language": "vi",
            "target_duration_sec": 100,
            "hook": "Aura-2 dua voice agent den hoi thoai nhanh hon.",
            "sections": [
                {
                    "section_id": f"section_{index + 1}",
                    "story_id": "story_42",
                    "section_type": section_type,
                    "headline": "Aura-2 voice agent",
                    "narration": (
                        f"Beat {index + 1} noi ve Aura-2, voice agent va moc do tre 300 milliseconds."
                    ),
                    "claims_ref": [f"story_42_fact_{(index % 7) + 1}"],
                    "citations": [source_citation],
                }
                for index, section_type in enumerate(section_types)
            ],
            "closing": "Ket lai, Aura-2 tap trung vao hoi thoai bang giong noi nhanh hon.",
            "source_links": ["https://example.com/aura-2"],
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            story_brief_path = temp / "story-brief.json"
            grounding_report_path = temp / "grounding-report.json"
            response_path = temp / "llm-response.json"
            output_path = temp / "script-draft.json"
            ranked_path.write_text(json.dumps(ranked_stories), encoding="utf-8")
            story_brief_path.write_text(json.dumps(story_brief), encoding="utf-8")
            grounding_report_path.write_text(json.dumps(grounding_report), encoding="utf-8")
            response_path.write_text(json.dumps(response_payload), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(generator_script),
                    "--input",
                    str(ranked_path),
                    "--story-brief",
                    str(story_brief_path),
                    "--grounding-report",
                    str(grounding_report_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))

        self.assert_valid_script_draft(payload)
        self.assertEqual("script_42dot_gleoai", payload["script_id"])
        self.assertEqual(8, len(payload["sections"]))
        self.assertEqual(MVP_V4_SECTION_TYPES, list(dict.fromkeys(section["section_type"] for section in payload["sections"])))
        self.assertNotIn(
            "Aura-2 improves voice agent latency:",
            "\n".join(section["narration"] for section in payload["sections"]),
        )


if __name__ == "__main__":
    unittest.main()
