from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
NARRATIVE_SCHEMA = PROJECT_ROOT / "schemas" / "v1" / "narrative-outline.schema.json"
SCRIPT_EVAL_SCHEMA = PROJECT_ROOT / "schemas" / "v1" / "professional-script-eval.schema.json"
SCRIPT_DRAFT_SCHEMA = PROJECT_ROOT / "schemas" / "v1" / "script-draft.schema.json"
PLANNER = PROJECT_ROOT / "scripts" / "generate-narrative-outline-llm.mjs"
EVALUATOR = PROJECT_ROOT / "scripts" / "generate-professional-script-eval-llm.mjs"
ORCHESTRATOR = PROJECT_ROOT / "scripts" / "run-professional-script-pipeline.mjs"
SCRIPT_WRITER = PROJECT_ROOT / "scripts" / "generate-script-draft-llm.mjs"
SCRIPT_CRITIC = PROJECT_ROOT / "scripts" / "generate-script-critique-llm.mjs"


def citation() -> dict[str, str]:
    return {
        "citation_id": "citation_1",
        "url": "https://example.com/voice-ai",
        "content_chunk_id": "chunk_1",
    }


def beat(index: int) -> dict[str, object]:
    return {
        "beat_id": f"beat_{index}",
        "role": [
            "hook",
            "context",
            "deep_explanation",
            "new_point",
            "real_world_impact",
            "closing",
        ][index - 1],
        "objective": f"Advance the story at beat {index}.",
        "new_information": [f"Specific sourced detail {index}."],
        "fact_ids": [f"fact_{index}"],
        "citation_ids": ["citation_1"],
        "transition_in": "Tiếp nối ý trước một cách tự nhiên.",
        "transition_out": "Dẫn sang ý tiếp theo một cách rõ ràng.",
    }


def narrative_outline() -> dict[str, object]:
    return {
        "schema_version": "1",
        "outline_id": "outline_story_42",
        "story_brief_id": "story_42_brief",
        "article_id": 42,
        "central_message": "Độ trễ thấp giúp voice agent hội thoại tự nhiên hơn.",
        "story_angle": "Giải thích vì sao một con số độ trễ thay đổi trải nghiệm.",
        "guiding_question": "Vì sao 300 mili giây lại đáng chú ý?",
        "mandatory_details": ["Aura-2", "300 milliseconds"],
        "forbidden_claims": ["Aura-2 is the fastest model in the world."],
        "beats": [beat(index) for index in range(1, 7)],
        "citations": [citation()],
        "validation": {"status": "valid", "retry_count": 0, "errors": []},
    }


def professional_eval(status: str = "pass") -> dict[str, object]:
    return {
        "schema_version": "1",
        "eval_id": "eval_script_42",
        "script_id": "script_42",
        "status": status,
        "scores": {
            "narrative_coherence": 8,
            "grounding": 9,
            "citation_coverage": 9,
            "transition_quality": 8,
            "specificity": 8,
            "clarity": 8,
            "pacing": 7,
            "voice_consistency": 8,
            "professional_tone": 8,
        },
        "hard_gate_errors": [],
        "revision_instructions": [],
        "manual_review_required": status != "pass",
        "manual_review_reasons": [] if status == "pass" else ["Narrative coherence is below threshold."],
    }


class ProfessionalScriptPipelineTests(unittest.TestCase):
    def run_node_json(self, source: str, *args: str) -> dict[str, object]:
        result = subprocess.run(
            ["node", "--input-type=module", "-e", source, *args],
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, result.returncode, result.stderr)
        return json.loads(result.stdout)

    def test_contract_files_and_commands_exist(self) -> None:
        package = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))

        for file_path in [NARRATIVE_SCHEMA, SCRIPT_EVAL_SCHEMA, PLANNER, EVALUATOR, ORCHESTRATOR]:
            self.assertTrue(file_path.is_file(), file_path)
        self.assertEqual(
            "node scripts/generate-narrative-outline-llm.mjs",
            package["scripts"]["mvp:v4:plan-narrative"],
        )
        self.assertEqual(
            "node scripts/generate-professional-script-eval-llm.mjs",
            package["scripts"]["mvp:v4:eval-script"],
        )
        self.assertEqual(
            "node scripts/run-professional-script-pipeline.mjs",
            package["scripts"]["mvp:v4:professional-script"],
        )

    def test_narrative_outline_schema_requires_six_to_eight_beats(self) -> None:
        schema = json.loads(NARRATIVE_SCHEMA.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        valid = narrative_outline()
        too_short = json.loads(json.dumps(valid))
        too_short["beats"] = too_short["beats"][:5]

        self.assertEqual([], list(validator.iter_errors(valid)))
        self.assertTrue(list(validator.iter_errors(too_short)))

    def test_narrative_outline_semantic_validation_rejects_duplicate_information(self) -> None:
        payload = narrative_outline()
        payload["beats"][1]["new_information"] = payload["beats"][0]["new_information"]
        result = self.run_node_json(
            "import {validateNarrativeOutline} from './scripts/lib/professional-script-policy.mjs';"
            "console.log(JSON.stringify(validateNarrativeOutline(JSON.parse(process.argv[1]))));",
            json.dumps(payload),
        )

        self.assertFalse(result["ok"])
        self.assertTrue(any("new information" in error.lower() for error in result["errors"]))

    def test_raw_article_chunking_is_stable_and_lossless(self) -> None:
        article = " ".join(f"sentence-{index}" for index in range(500))
        result = self.run_node_json(
            "import {chunkRawArticle} from './scripts/lib/professional-script-policy.mjs';"
            "const chunks=chunkRawArticle(process.argv[1],{maxCharacters:500});"
            "console.log(JSON.stringify({chunks,text:chunks.map(x=>x.text).join(' ')}));",
            article,
        )

        self.assertGreater(len(result["chunks"]), 1)
        self.assertEqual("chunk_1", result["chunks"][0]["chunk_id"])
        self.assertEqual(article, result["text"])

    def test_professional_eval_policy_enforces_balanced_thresholds(self) -> None:
        schema = json.loads(SCRIPT_EVAL_SCHEMA.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        revision = professional_eval(status="revision_required")
        revision["scores"]["narrative_coherence"] = 7
        revision["revision_instructions"] = ["Improve the narrative through-line."]

        self.assertEqual([], list(validator.iter_errors(professional_eval())))
        self.assertEqual([], list(validator.iter_errors(revision)))
        result = self.run_node_json(
            "import {applyProfessionalEvalPolicy} from './scripts/lib/professional-script-policy.mjs';"
            "console.log(JSON.stringify(applyProfessionalEvalPolicy(JSON.parse(process.argv[1]))));",
            json.dumps(revision),
        )
        self.assertEqual("revision_required", result["status"])
        self.assertTrue(result["manual_review_required"])

    def test_editorial_policy_flags_repetition_and_missing_continuous_narration(self) -> None:
        script = {
            "sections": [
                {"section_id": "section_1", "narration": "Aura-2 giảm độ trễ xuống 300 mili giây."},
                {"section_id": "section_2", "narration": "Aura-2 giảm độ trễ xuống 300 mili giây."},
            ]
        }
        result = self.run_node_json(
            "import {evaluateEditorialQuality} from './scripts/lib/professional-script-policy.mjs';"
            "console.log(JSON.stringify(evaluateEditorialQuality(JSON.parse(process.argv[1]))));",
            json.dumps(script),
        )

        self.assertFalse(result["ok"])
        self.assertTrue(any("continuous_narration" in error for error in result["errors"]))
        self.assertTrue(any("repeated" in error.lower() for error in result["errors"]))

    def test_professional_script_draft_contract_preserves_outline_and_continuous_narration(self) -> None:
        schema = json.loads(SCRIPT_DRAFT_SCHEMA.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        source_citation = {
            "url": "https://example.com/voice-ai",
            "source_id": "voice-ai-news",
            "title": "Voice AI update",
        }
        sections = [
            {
                "section_id": f"section_{index}",
                "story_id": "story_42",
                "section_type": "context",
                "headline": f"Beat {index}",
                "narration": f"Ý hoàn chỉnh số {index}.",
                "claims_ref": ["claim_1"],
                "citations": [source_citation],
            }
            for index in range(1, 16)
        ]
        payload = {
            "schema_version": "1",
            "script_id": "script_42",
            "narrative_outline_id": "outline_story_42",
            "language": "vi",
            "target_duration_sec": 105,
            "hook": "Một chi tiết đáng chú ý.",
            "continuous_narration": " ".join(section["narration"] for section in sections),
            "sections": sections,
            "closing": "Đây là điều cần theo dõi.",
            "source_links": ["https://example.com/voice-ai"],
            "claim_mappings": [
                {"claim_id": "claim_1", "fact_id": "fact_1", "citation_ids": ["citation_1"]}
            ],
        }

        self.assertEqual([], list(validator.iter_errors(payload)))
        self.assertIn("manual_review_required", schema["properties"])
        self.assertIn("manual_review_reasons", schema["properties"])

    def test_editorial_policy_requires_lossless_fifteen_to_twenty_two_sections(self) -> None:
        sections = [
            {"section_id": f"section_{index}", "narration": f"Ý hoàn chỉnh số {index}."}
            for index in range(1, 16)
        ]
        script = {
            "continuous_narration": " ".join(section["narration"] for section in sections),
            "sections": sections,
        }
        valid = self.run_node_json(
            "import {evaluateEditorialQuality} from './scripts/lib/professional-script-policy.mjs';"
            "console.log(JSON.stringify(evaluateEditorialQuality(JSON.parse(process.argv[1]))));",
            json.dumps(script),
        )
        too_short = json.loads(json.dumps(script))
        too_short["sections"] = too_short["sections"][:14]
        invalid = self.run_node_json(
            "import {evaluateEditorialQuality} from './scripts/lib/professional-script-policy.mjs';"
            "console.log(JSON.stringify(evaluateEditorialQuality(JSON.parse(process.argv[1]))));",
            json.dumps(too_short),
        )

        self.assertTrue(valid["ok"])
        self.assertFalse(invalid["ok"])
        self.assertTrue(any("15-22" in error for error in invalid["errors"]))

    def test_script_writer_command_uses_narrative_outline(self) -> None:
        package = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        source = SCRIPT_WRITER.read_text(encoding="utf-8")

        self.assertIn("--narrative-outline data/narrative-outlines/latest.json", package["scripts"]["mvp:v4:generate-script"])
        self.assertIn('"--narrative-outline"', source)
        self.assertIn("continuous_narration", source)

    def test_script_writer_normalizes_language_aliases_to_vi(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "script.json"
            source_citation = {
                "url": "https://example.com/voice-ai",
                "source_id": "voice-ai-news",
                "title": "Voice AI update",
                "published_at": "2026-06-10T00:00:00+00:00",
            }
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Voice AI update",
                                "url": source_citation["url"],
                                "source_id": source_citation["source_id"],
                                "published_at": source_citation["published_at"],
                                "summary": "Aura-2 reaches 300 milliseconds.",
                                "content_text": "Aura-2 reaches 300 milliseconds for voice agents. " * 80,
                                "claims": [
                                    {
                                        "claim_id": "claim_1",
                                        "text": "Aura-2 reaches 300 milliseconds for voice agents.",
                                        "citations": [source_citation],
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
                        "script_id": "script_42",
                        "language": "Vietnamese",
                        "target_duration_sec": 60,
                        "hook": "Aura-2 chạm mốc 300 milliseconds.",
                        "sections": [
                            {
                                "section_id": "section_1",
                                "story_id": "story_42",
                                "section_type": "hook",
                                "headline": "Aura-2",
                                "narration": "Aura-2 chạm mốc 300 milliseconds cho voice agents.",
                                "claims_ref": ["story_42_claim_1"],
                                "citations": [source_citation],
                            }
                        ],
                        "closing": "Đây là điểm cần theo dõi.",
                        "source_links": [source_citation["url"]],
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(SCRIPT_WRITER),
                    "--input",
                    str(ranked_path),
                    "--response-file",
                    str(response_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            output = json.loads(output_path.read_text(encoding="utf-8"))
        self.assertEqual("vi", output["language"])

    def test_professional_llm_agents_have_separate_timeout_retry_and_response_limits(self) -> None:
        planner_source = PLANNER.read_text(encoding="utf-8")
        writer_source = SCRIPT_WRITER.read_text(encoding="utf-8")
        critic_source = SCRIPT_CRITIC.read_text(encoding="utf-8")
        eval_source = EVALUATOR.read_text(encoding="utf-8")

        for source, timeout_env, limit_env in [
            (planner_source, "NARRATIVE_PLANNER_TIMEOUT_MS", "NARRATIVE_PLANNER_RESPONSE_LIMIT_BYTES"),
            (writer_source, "SCRIPT_WRITER_TIMEOUT_MS", "SCRIPT_WRITER_RESPONSE_LIMIT_BYTES"),
            (critic_source, "SCRIPT_CRITIC_TIMEOUT_MS", "SCRIPT_CRITIC_RESPONSE_LIMIT_BYTES"),
            (eval_source, "SCRIPT_EVAL_TIMEOUT_MS", "SCRIPT_EVAL_RESPONSE_LIMIT_BYTES"),
        ]:
            self.assertIn(timeout_env, source)
            self.assertIn(limit_env, source)
            self.assertIn("withLlmRetries", source)
            self.assertIn("readResponseJsonWithLimit", source)

    def test_node_llm_scripts_load_project_dotenv_without_overwriting_existing_env(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            dotenv = temp / ".env"
            dotenv.write_text(
                "\n".join(
                    [
                        "OPENAI_API_KEY=<from-dotenv>",
                        "SCRIPT_WRITER_MODEL=from-dotenv-model",
                        "EXISTING_VALUE=from-dotenv",
                    ],
                ),
                encoding="utf-8",
            )
            result = self.run_node_json(
                "import {loadDotenv} from './scripts/lib/load-env.mjs';"
                "const env={EXISTING_VALUE:'from-process'};"
                "loadDotenv({cwd:process.argv[1], env});"
                "console.log(JSON.stringify(env));",
                str(temp),
            )

        self.assertEqual("<from-dotenv>", result["OPENAI_API_KEY"])
        self.assertEqual("from-dotenv-model", result["SCRIPT_WRITER_MODEL"])
        self.assertEqual("from-process", result["EXISTING_VALUE"])

    def test_orchestrator_builds_complete_professional_script_sequence(self) -> None:
        result = self.run_node_json(
            "import {buildProfessionalScriptCommands} from './scripts/run-professional-script-pipeline.mjs';"
            "console.log(JSON.stringify(buildProfessionalScriptCommands({runId:'test-run'})));",
        )

        self.assertEqual(
            ["plan-narrative", "generate-script", "critique-script", "eval-script"],
            [step["name"] for step in result],
        )
        self.assertTrue(any("--narrative-outline" in argument for argument in result[1]["args"]))
        self.assertTrue(any("--llm-run-id" in argument for argument in result[0]["args"]))

    def test_orchestrator_marks_script_for_manual_review_when_final_eval_fails(self) -> None:
        script = {"script_id": "script_42", "sections": []}
        evaluation = professional_eval(status="revision_required")
        result = self.run_node_json(
            "import {applyFinalEvalStatus} from './scripts/run-professional-script-pipeline.mjs';"
            "console.log(JSON.stringify(applyFinalEvalStatus(JSON.parse(process.argv[1]),JSON.parse(process.argv[2]))));",
            json.dumps(script),
            json.dumps(evaluation),
        )

        self.assertTrue(result["manual_review_required"])
        self.assertEqual(evaluation["manual_review_reasons"], result["manual_review_reasons"])

    def test_professional_eval_converts_to_final_revision_critique(self) -> None:
        evaluation = professional_eval(status="revision_required")
        evaluation["revision_instructions"] = ["Improve continuity between ideas."]
        result = self.run_node_json(
            "import {professionalEvalToRevisionCritique} from './scripts/run-professional-script-pipeline.mjs';"
            "console.log(JSON.stringify(professionalEvalToRevisionCritique(JSON.parse(process.argv[1]))));",
            json.dumps(evaluation),
        )

        self.assertEqual("revision_required", result["status"])
        self.assertTrue(result["hard_gates"]["grounding"])
        self.assertTrue(any("continuity" in finding["instruction"] for finding in result["findings"]))
        self.assertTrue(all(finding["must_fix"] for finding in result["findings"]))

    def test_targeted_revision_preserves_professional_script_fields(self) -> None:
        original = {
            "script_id": "script_42",
            "narrative_outline_id": "outline_story_42",
            "continuous_narration": "Idea one. Idea two.",
            "source_links": ["https://example.com/voice-ai"],
            "claim_mappings": [{"claim_id": "claim_1", "fact_id": "fact_1", "citation_ids": ["citation_1"]}],
            "sections": [
                {
                    "section_id": "section_1",
                    "story_id": "story_42",
                    "narration": "Idea one.",
                    "claims_ref": ["claim_1"],
                    "citations": [citation()],
                }
            ],
        }
        proposed = {
            "script_id": "script_42",
            "sections": [
                {
                    "section_id": "section_1",
                    "story_id": "story_42",
                    "narration": "Idea one revised.",
                    "claims_ref": ["claim_1"],
                    "citations": [citation()],
                }
            ],
        }
        result = self.run_node_json(
            "import {normalizeRevisionSourceLocks} from './scripts/revise-script-draft-llm.mjs';"
            "console.log(JSON.stringify(normalizeRevisionSourceLocks({original:JSON.parse(process.argv[1]),proposed:JSON.parse(process.argv[2]),critique:{findings:[]}})));",
            json.dumps(original),
            json.dumps(proposed),
        )

        self.assertEqual("outline_story_42", result["narrative_outline_id"])
        self.assertIn("Idea one revised.", result["continuous_narration"])

    def test_narrative_planner_normalizes_fixture_and_records_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            brief_path = temp / "brief.json"
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "outline.json"
            run_root = temp / "llm-runs"
            brief_path.write_text(
                json.dumps(
                    {
                        "story_brief_id": "story_42_brief",
                        "article_id": 42,
                        "main_event": {"fact_id": "fact_1", "text": "Aura-2 launched.", "citations": ["citation_1"]},
                        "citations": [citation()],
                    }
                ),
                encoding="utf-8",
            )
            ranked_path.write_text(
                json.dumps({"stories": [{"article_id": 42, "content_text": "Raw article detail " * 100}]}),
                encoding="utf-8",
            )
            response_path.write_text(json.dumps(narrative_outline()), encoding="utf-8")
            result = subprocess.run(
                [
                    "node",
                    str(PLANNER),
                    "--story-brief",
                    str(brief_path),
                    "--ranked-stories",
                    str(ranked_path),
                    "--response-file",
                    str(response_path),
                    "--output",
                    str(output_path),
                    "--llm-run-root",
                    str(run_root),
                    "--llm-run-id",
                    "planner-test",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            output = json.loads(output_path.read_text(encoding="utf-8"))
            artifact = json.loads(
                next((run_root / "planner-test" / "narrative_planner").glob("*.json")).read_text(encoding="utf-8")
            )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(6, len(output["beats"]))
        self.assertTrue(artifact["validation"]["ok"])
        self.assertGreater(len(artifact["prompt_input"]["raw_article_chunks"]), 0)

    def test_narrative_planner_normalizes_partial_llm_outline_against_story_brief(self) -> None:
        raw_outline = {
            "centralMessage": "Batch diarization helps teams separate speakers faster.",
            "storyAngle": "Explain why speaker labels matter in voice AI workflows.",
            "guidingQuestion": "Why does batch diarization matter?",
            "beats": [
                {"beat_id": "beat_1", "role": "opening", "objective": "Hook", "new_information": "Speaker labels reduce review time."},
                {"beat_id": "beat_2", "role": "background", "objective": "Context", "new_information": "Diarization separates multiple speakers."},
                {"beat_id": "beat_3", "role": "explanation", "objective": "Explain", "new_information": "Batch workflows process uploaded recordings."},
                {"beat_id": "beat_4", "role": "main_point", "objective": "New point", "new_information": "The article focuses on voice AI tooling."},
                {"beat_id": "beat_5", "role": "impact", "objective": "Impact", "new_information": "Developers can build clearer transcripts."},
                {"beat_id": "beat_6", "role": "closing", "objective": "Close", "new_information": "The next signal is adoption."},
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            brief_path = temp / "brief.json"
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "outline.json"
            brief_path.write_text(
                json.dumps(
                    {
                        "story_brief_id": "brief_42",
                        "article_id": 42,
                        "main_event": {
                            "fact_id": "fact_1",
                            "text": "Batch diarization separates speakers in uploaded audio.",
                            "citations": ["citation_1"],
                        },
                        "citations": [citation()],
                    },
                ),
                encoding="utf-8",
            )
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 42,
                                "title": "Batch diarization update",
                                "content_text": "Batch diarization separates speakers in uploaded audio. " * 80,
                            }
                        ]
                    },
                ),
                encoding="utf-8",
            )
            response_path.write_text(json.dumps(raw_outline), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(PLANNER),
                    "--story-brief",
                    str(brief_path),
                    "--ranked-stories",
                    str(ranked_path),
                    "--response-file",
                    str(response_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            output = json.loads(output_path.read_text(encoding="utf-8"))
        self.assertEqual("1", output["schema_version"])
        self.assertEqual("brief_42", output["story_brief_id"])
        self.assertEqual(42, output["article_id"])
        self.assertEqual("hook", output["beats"][0]["role"])
        self.assertIsInstance(output["beats"][0]["new_information"], list)
        self.assertEqual(["citation_1"], output["beats"][0]["citation_ids"])

    def test_narrative_planner_pads_short_llm_outline_to_minimum_six_beats(self) -> None:
        raw_outline = {
            "centralMessage": "Restaurant voice AI needs reliable speech recognition.",
            "beats": [
                {"beat_id": "beat_1", "role": "opening", "objective": "Hook", "new_information": "Voice AI can take phone orders."},
                {"beat_id": "beat_2", "role": "background", "objective": "Context", "new_information": "Restaurants still depend on calls."},
                {"beat_id": "beat_3", "role": "impact", "objective": "Impact", "new_information": "Accurate ASR reduces missed orders."},
            ],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            brief_path = temp / "brief.json"
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "outline.json"
            brief_path.write_text(
                json.dumps(
                    {
                        "story_brief_id": "brief_restaurant_voice_ai",
                        "article_id": 18,
                        "main_event": {
                            "fact_id": "fact_1",
                            "text": "The article describes restaurant voice AI for handling calls.",
                            "citations": ["citation_1"],
                        },
                        "context": [
                            {
                                "fact_id": f"fact_{index}",
                                "text": f"Sourced restaurant voice AI detail {index}.",
                                "citations": ["citation_1"],
                            }
                            for index in range(2, 7)
                        ],
                        "citations": [citation()],
                    },
                ),
                encoding="utf-8",
            )
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 18,
                                "title": "Restaurant voice AI update",
                                "url": "https://example.com/restaurant-voice-ai",
                                "content_text": "Restaurant voice AI handles calls with speech recognition. " * 80,
                            }
                        ]
                    },
                ),
                encoding="utf-8",
            )
            response_path.write_text(json.dumps(raw_outline), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(PLANNER),
                    "--story-brief",
                    str(brief_path),
                    "--ranked-stories",
                    str(ranked_path),
                    "--response-file",
                    str(response_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            output = json.loads(output_path.read_text(encoding="utf-8"))
        self.assertEqual(6, len(output["beats"]))
        self.assertEqual("closing", output["beats"][-1]["role"])
        self.assertTrue(all(beat["citation_ids"] for beat in output["beats"]))
        self.assertTrue(all(beat["new_information"] for beat in output["beats"]))

    def test_narrative_planner_deduplicates_mandatory_details_from_llm(self) -> None:
        raw_outline = narrative_outline()
        raw_outline["mandatory_details"] = [
            "Batch diarization V2 improves speaker labels.",
            "Batch diarization V2 improves speaker labels.",
            "Expanded training data and a new speaker embedding model.",
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            brief_path = temp / "brief.json"
            ranked_path = temp / "ranked.json"
            response_path = temp / "response.json"
            output_path = temp / "outline.json"
            brief_path.write_text(
                json.dumps(
                    {
                        "story_brief_id": "brief_diarization",
                        "article_id": 15,
                        "main_event": {
                            "fact_id": "fact_1",
                            "text": "Batch diarization V2 improves speaker labels.",
                            "citations": ["citation_1"],
                        },
                        "citations": [citation()],
                    },
                ),
                encoding="utf-8",
            )
            ranked_path.write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "article_id": 15,
                                "title": "Batch diarization update",
                                "url": "https://example.com/batch-diarization",
                                "content_text": "Batch diarization V2 improves speaker labels. " * 80,
                            }
                        ]
                    },
                ),
                encoding="utf-8",
            )
            response_path.write_text(json.dumps(raw_outline), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(PLANNER),
                    "--story-brief",
                    str(brief_path),
                    "--ranked-stories",
                    str(ranked_path),
                    "--response-file",
                    str(response_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            output = json.loads(output_path.read_text(encoding="utf-8"))
        self.assertEqual(len(output["mandatory_details"]), len(set(output["mandatory_details"])))

    def test_professional_eval_agent_marks_low_score_for_manual_review(self) -> None:
        response = professional_eval(status="revision_required")
        response["scores"]["narrative_coherence"] = 6
        response["revision_instructions"] = ["Strengthen transitions."]
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            script_path = temp / "script.json"
            response_path = temp / "response.json"
            output_path = temp / "eval.json"
            script_path.write_text(
                json.dumps(
                    {
                        "script_id": "script_42",
                        "continuous_narration": "Một narration liền mạch.",
                        "sections": [{"section_id": "section_1", "narration": "Một narration liền mạch."}],
                    }
                ),
                encoding="utf-8",
            )
            response_path.write_text(json.dumps(response), encoding="utf-8")
            result = subprocess.run(
                [
                    "node",
                    str(EVALUATOR),
                    "--script",
                    str(script_path),
                    "--response-file",
                    str(response_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            output = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("revision_required", output["status"])
        self.assertTrue(output["manual_review_required"])

    def test_professional_eval_agent_normalizes_partial_llm_response(self) -> None:
        response = {
            "summary": "The script is usable but needs tighter pacing.",
            "overall_status": "revision_required",
            "scores": {
                "narrative": 8,
                "grounding": 9,
                "citations": 9,
                "transitions": 7,
                "specificity": 8,
                "clarity": 8,
                "pacing": 6,
                "voice": 8,
                "tone": 8,
            },
            "recommendations": ["Shorten a few sections."],
        }
        sections = [
            {"section_id": f"section_{index}", "narration": f"Complete idea {index}."}
            for index in range(1, 16)
        ]
        script = {
            "script_id": "script_42",
            "continuous_narration": " ".join(section["narration"] for section in sections),
            "sections": sections,
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            script_path = temp / "script.json"
            response_path = temp / "response.json"
            output_path = temp / "eval.json"
            script_path.write_text(json.dumps(script), encoding="utf-8")
            response_path.write_text(json.dumps(response), encoding="utf-8")
            result = subprocess.run(
                [
                    "node",
                    str(EVALUATOR),
                    "--script",
                    str(script_path),
                    "--response-file",
                    str(response_path),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, result.returncode, result.stderr)
            output = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual("1", output["schema_version"])
        self.assertEqual("eval_script_42", output["eval_id"])
        self.assertEqual("script_42", output["script_id"])
        self.assertEqual(8, output["scores"]["narrative_coherence"])
        self.assertEqual(9, output["scores"]["citation_coverage"])
        self.assertEqual("revision_required", output["status"])
        self.assertIn("Shorten a few sections.", output["revision_instructions"])


if __name__ == "__main__":
    unittest.main()
