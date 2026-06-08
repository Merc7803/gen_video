from __future__ import annotations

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


if __name__ == "__main__":
    unittest.main()
