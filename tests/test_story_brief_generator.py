from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "story-brief.schema.json"
GENERATOR_PATH = PROJECT_ROOT / "scripts" / "generate-story-brief-llm.mjs"


def ranked_story_payload() -> dict[str, Any]:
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
                "matched_evidence": ["reduces endpointing latency to 300 milliseconds"],
                "best_angle": "Faster turn taking for voice agents",
                "risks": ["The article does not provide an independent benchmark."],
            }
        ]
    }


def citation() -> dict[str, str]:
    return {
        "citation_id": "citation_1",
        "url": "https://example.com/aura-2",
        "content_chunk_id": "chunk_1",
        "evidence_text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
    }


def fact(fact_id: str, text: str, evidence_type: str = "source_fact") -> dict[str, Any]:
    return {
        "fact_id": fact_id,
        "text": text,
        "evidence_type": evidence_type,
        "citations": ["citation_1"],
        "confidence": 0.95,
    }


def valid_story_brief_response() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "story_brief_id": "story_42_brief",
        "article_id": 42,
        "title": "Aura-2 improves voice agent latency",
        "source_id": "voice-ai-news",
        "source_url": "https://example.com/aura-2",
        "published_at": "2026-06-09T08:00:00+00:00",
        "main_event": fact("fact_1", "Deepgram introduced Aura-2 for realtime voice agents."),
        "context": [
            fact(
                "fact_2",
                "Faster turn taking matters for spoken conversational applications.",
                "supported_interpretation",
            )
        ],
        "what_is_new": [
            fact("fact_3", "Aura-2 reduces endpointing latency to 300 milliseconds.")
        ],
        "important_details": [
            fact("fact_4", "Aura-2 is intended for realtime voice agents.")
        ],
        "numbers": [
            fact("fact_5", "The stated endpointing latency is 300 milliseconds.")
        ],
        "entities": [fact("fact_6", "Deepgram introduced Aura-2.")],
        "impacts": [
            fact(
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
        "citations": [citation()],
        "validation": {"status": "valid", "retry_count": 0},
    }


def near_schema_llm_response() -> dict[str, Any]:
    inline_citation = {
        "url": "https://example.com/aura-2",
        "content_chunk_id": "chunk_1",
        "evidence_text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
    }
    return {
        "main_event": {
            "fact_id": "fact_1",
            "text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
            "evidence_type": "source_fact",
            "citations": [inline_citation],
            "confidence": 0.95,
        },
        "context": [],
        "what_is_new": [],
        "important_details": [
            {
                "fact_id": "fact_2",
                "text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
                "evidence_type": "source_fact",
                "citations": [inline_citation],
                "confidence": 0.95,
            }
        ],
        "entities": [],
        "impacts": [],
    }


def near_schema_response_with_top_level_citations() -> dict[str, Any]:
    return {
        "story_brief_id": "story_42_brief",
        "main_event": {
            "fact_id": "fact_1",
            "text": "Deepgram introduced Aura-2 for realtime voice agents.",
            "evidence_type": "source_fact",
            "citations": ["citation_1"],
            "confidence": "high",
        },
        "context": {
            "fact_id": "fact_2",
            "text": "Aura-2 targets faster spoken conversations.",
            "evidence_type": "source_fact",
            "citations": ["citation_1"],
            "confidence": "high",
        },
        "what_is_new": {
            "fact_id": "fact_3",
            "text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
            "evidence_type": "source_fact",
            "citations": ["citation_1"],
            "confidence": "high",
        },
        "important_details": [
            {
                "fact_id": "fact_4",
                "text": "Aura-2 is intended for realtime voice agents.",
                "evidence_type": "source_fact",
                "citations": ["citation_1"],
                "confidence": "medium",
            }
        ],
        "numbers": [],
        "entities": [],
        "impacts": [],
        "risks": [],
        "evidence_gaps": [
            {
                "fact_id": "fact_5",
                "text": "The article does not provide an independent benchmark.",
                "evidence_type": "supported_interpretation",
                "citations": [],
                "confidence": "medium",
            }
        ],
        "top_level_citations": [citation()],
    }


def near_schema_response_with_chunk_ids_as_citations() -> dict[str, Any]:
    return {
        "story_brief_id": "story_42_brief",
        "main_event": {
            "fact_id": "event_1",
            "text": "Deepgram introduced Aura-2 for realtime voice agents.",
            "citations": ["claim_1"],
        },
        "context": {
            "fact_id": "context_1",
            "text": "Aura-2 targets faster spoken conversations.",
            "citations": ["claim_1"],
        },
        "what_is_new": {
            "fact_id": "new_1",
            "text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
            "citations": ["chunk_1"],
        },
        "important_details": [
            {
                "fact_id": "details_1",
                "text": "Aura-2 is intended for realtime voice agents.",
                "evidence_type": "source_fact",
                "citations": ["chunk_1"],
                "confidence": "high",
            }
        ],
        "numbers": [],
        "entities": [],
        "impacts": [],
        "risks": [],
        "evidence_gaps": [],
        "top_level_citations": [
            {
                "citation_id": "claim_1",
                "url": "https://example.com/aura-2",
                "evidence_text": "Aura-2 improves voice agent latency",
            }
        ],
    }


def near_schema_response_with_url_citation_ids() -> dict[str, Any]:
    citation_id = "https://example.com/aura-2"
    return {
        "story_brief_id": "story_42_brief",
        "main_event": {
            "fact_id": "event_1",
            "text": "Deepgram introduced Aura-2 for realtime voice agents.",
            "evidence_type": "source_fact",
            "citations": [citation_id],
            "confidence": "high",
        },
        "context": [],
        "what_is_new": [],
        "important_details": [
            {
                "fact_id": "details_1",
                "text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
                "evidence_type": "source_fact",
                "citations": [citation_id],
                "confidence": "high",
            }
        ],
        "numbers": [],
        "entities": [],
        "impacts": [],
        "risks": [],
        "evidence_gaps": [],
        "top_level_citations": [
            {
                "citation_id": citation_id,
                "url": "https://example.com/aura-2",
                "content_chunk_id": "chunk_1",
                "evidence_text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
            }
        ],
    }


class StoryBriefGeneratorTests(unittest.TestCase):
    def test_generates_valid_story_brief_and_llm_artifact(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(
            "node scripts/generate-story-brief-llm.mjs",
            package_json["scripts"]["mvp:v4:generate-story-brief"],
        )
        self.assertTrue(SCHEMA_PATH.is_file())
        self.assertTrue(GENERATOR_PATH.is_file())

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            llm_root = temp / "llm-runs"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(json.dumps(valid_story_brief_response()), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
                    "--input",
                    str(ranked_path),
                    "--output",
                    str(output_path),
                    "--response-file",
                    str(response_path),
                    "--llm-run-root",
                    str(llm_root),
                    "--llm-run-id",
                    "run-1",
                    "--llm-item-id",
                    "story-42",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload))
            artifact = json.loads(
                (llm_root / "run-1" / "story_brief_agent" / "story-42.json").read_text(encoding="utf-8")
            )

        self.assertEqual([], errors)
        self.assertEqual(42, payload["article_id"])
        self.assertEqual("valid", payload["validation"]["status"])
        self.assertEqual("story_brief_agent", artifact["agent"])
        self.assertEqual(payload, artifact["normalized_output"])
        self.assertEqual({"ok": True, "errors": []}, artifact["validation"])

    def test_normalizes_near_schema_llm_response_with_inline_citations(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(json.dumps(near_schema_llm_response()), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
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
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            errors = list(
                Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload)
            )

        self.assertEqual([], errors)
        self.assertEqual("story_42_brief", payload["story_brief_id"])
        self.assertEqual([], payload["numbers"])
        self.assertEqual([], payload["risks"])
        self.assertEqual([], payload["evidence_gaps"])
        self.assertEqual(["citation_1"], payload["main_event"]["citations"])
        self.assertEqual(["citation_1"], payload["important_details"][0]["citations"])
        self.assertEqual([citation()], payload["citations"])

    def test_normalizes_top_level_citations_confidence_labels_and_evidence_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(
                json.dumps(near_schema_response_with_top_level_citations()),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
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
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            errors = list(
                Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload)
            )

        self.assertEqual([], errors)
        self.assertNotIn("top_level_citations", payload)
        self.assertEqual(0.9, payload["main_event"]["confidence"])
        self.assertEqual(0.7, payload["important_details"][0]["confidence"])
        self.assertEqual([citation()], payload["citations"])
        self.assertEqual(
            [
                {
                    "text": "The article does not provide an independent benchmark.",
                    "reason": "insufficient_evidence",
                    "related_chunk_ids": ["chunk_1"],
                }
            ],
            payload["evidence_gaps"],
        )

    def test_normalizes_chunk_ids_as_citations_and_repairs_unsupported_evidence_text(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(
                json.dumps(near_schema_response_with_chunk_ids_as_citations()),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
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
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            errors = list(
                Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload)
            )

        self.assertEqual([], errors)
        citation_ids = {item["citation_id"] for item in payload["citations"]}
        self.assertIn("claim_1", citation_ids)
        self.assertIn("chunk_1", citation_ids)
        self.assertEqual(["chunk_1"], payload["what_is_new"][0]["citations"])
        for item in payload["citations"]:
            self.assertIn(item["evidence_text"], ranked_story_payload()["stories"][0]["content_text"])

    def test_normalizes_url_citation_ids_to_schema_safe_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(
                json.dumps(near_schema_response_with_url_citation_ids()),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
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
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            errors = list(
                Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload)
            )

        self.assertEqual([], errors)
        self.assertEqual(["citation_1"], payload["main_event"]["citations"])
        self.assertEqual(["citation_1"], payload["important_details"][0]["citations"])
        self.assertEqual("citation_1", payload["citations"][0]["citation_id"])

    def test_normalizes_story_brief_id_to_schema_safe_lowercase_id(self) -> None:
        response = valid_story_brief_response()
        response["story_brief_id"] = "42dot In-Car AI Agent Launch"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(json.dumps(response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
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

        self.assertEqual("42dot_in-car_ai_agent_launch", payload["story_brief_id"])

    def test_moves_uncited_risks_to_evidence_gaps(self) -> None:
        response = valid_story_brief_response()
        response["risks"] = [
            {
                "fact_id": "risk_1",
                "text": "The article does not prove deployment readiness.",
                "evidence_type": "supported_interpretation",
                "citations": [],
                "confidence": 0.5,
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(json.dumps(response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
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
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            errors = list(
                Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload)
            )

        self.assertEqual([], errors)
        self.assertEqual([], payload["risks"])
        self.assertTrue(
            any("deployment readiness" in gap["text"] for gap in payload["evidence_gaps"])
        )

    def test_moves_string_risks_to_evidence_gaps(self) -> None:
        response = valid_story_brief_response()
        response["risks"] = [
            "The article does not prove deployment readiness.",
            "Independent benchmarks are not included.",
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(json.dumps(response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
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
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            errors = list(
                Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload)
            )

        self.assertEqual([], errors)
        self.assertEqual([], payload["risks"])
        self.assertTrue(
            any("deployment readiness" in gap["text"] for gap in payload["evidence_gaps"])
        )
        self.assertTrue(
            any("Independent benchmarks" in gap["text"] for gap in payload["evidence_gaps"])
        )

    def test_uses_cited_main_event_when_all_important_details_are_uncited(self) -> None:
        response = valid_story_brief_response()
        response["important_details"] = [
            {
                "fact_id": "detail_without_citation",
                "text": "This unsupported detail should become an evidence gap.",
                "evidence_type": "source_fact",
                "citations": [],
                "confidence": 0.8,
            }
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(json.dumps(response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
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

        self.assertEqual(1, len(payload["important_details"]))
        self.assertEqual(payload["main_event"]["text"], payload["important_details"][0]["text"])
        self.assertEqual(
            payload["main_event"]["citations"],
            payload["important_details"][0]["citations"],
        )
        self.assertNotEqual(
            payload["main_event"]["fact_id"],
            payload["important_details"][0]["fact_id"],
        )
        self.assertTrue(
            any(
                "unsupported detail" in gap["text"].lower()
                for gap in payload["evidence_gaps"]
            )
        )

    def test_rejects_evidence_text_not_present_in_referenced_chunk(self) -> None:
        response = valid_story_brief_response()
        response["citations"][0]["evidence_text"] = "A claim that is absent from the source."

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "story-brief.json"
            ranked_path.write_text(json.dumps(ranked_story_payload()), encoding="utf-8")
            response_path.write_text(json.dumps(response), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(GENERATOR_PATH),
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
        self.assertIn("evidence_text is not present", result.stderr)

    def test_retry_helper_allows_two_repairs_after_initial_failure(self) -> None:
        result = subprocess.run(
            [
                "node",
                "--input-type=module",
                "-e",
                (
                    "import {runWithValidationRetries} from './scripts/generate-story-brief-llm.mjs';"
                    "let attempts = 0;"
                    "const result = await runWithValidationRetries(async () => {"
                    " attempts += 1;"
                    " if (attempts < 3) throw new Error('invalid');"
                    " return {ok: true};"
                    "});"
                    "console.log(JSON.stringify({attempts, result}));"
                ),
            ],
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual({"attempts": 3, "result": {"ok": True}}, json.loads(result.stdout))

    def test_chunking_preserves_the_complete_article_content(self) -> None:
        result = subprocess.run(
            [
                "node",
                "--input-type=module",
                "-e",
                (
                    "import {chunkArticleContent} from './scripts/generate-story-brief-llm.mjs';"
                    "const content = 'a'.repeat(15000);"
                    "const chunks = chunkArticleContent(content);"
                    "console.log(JSON.stringify({length: chunks.map((item) => item.text).join('').length}));"
                ),
            ],
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual({"length": 15000}, json.loads(result.stdout))

    def test_script_writer_v4_rejects_unvalidated_story_brief(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        generate_script_command = package_json["scripts"]["mvp:v4:generate-script"]
        self.assertIn("--story-brief data/story-briefs/latest.json", generate_script_command)
        self.assertIn("--grounding-report data/grounding-reports/latest.json", generate_script_command)
        self.assertIn("--narrative-outline data/narrative-outlines/latest.json", generate_script_command)
        story_brief = valid_story_brief_response()
        story_brief["validation"] = {"status": "failed", "retry_count": 2}

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            story_brief_path = temp / "story-brief.json"
            output_path = temp / "script-draft.json"
            story_brief_path.write_text(json.dumps(story_brief), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"),
                    "--story-brief",
                    str(story_brief_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("StoryBrief validation status must be valid", result.stderr)

    def test_readme_story_brief_todos_are_completed(self) -> None:
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        expected = [
            "- [x] Thiết kế schema `StoryBrief`",
            "- [x] Tạo `StoryBrief` từ toàn bộ nội dung và metadata của bài viết top 1",
            "- [x] Ép mọi dữ kiện trong `StoryBrief` phải liên kết với citation hợp lệ",
            "- [x] Phân biệt dữ kiện từ bài viết, diễn giải được phép và thông tin không đủ bằng chứng",
            "- [x] Validate `StoryBrief` trước khi chuyển sang Script Writer Agent",
            "- [x] Lưu artifact vào `data/story-briefs/latest.json`",
        ]
        for item in expected:
            self.assertIn(item, readme)


if __name__ == "__main__":
    unittest.main()
