from __future__ import annotations

import json
import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "script-critique.schema.json"
SCRIPT_DRAFT_SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "script-draft.schema.json"
CRITIC_PATH = PROJECT_ROOT / "scripts" / "generate-script-critique-llm.mjs"
REVISION_PATH = PROJECT_ROOT / "scripts" / "revise-script-draft-llm.mjs"
REVIEW_LOOP_PATH = PROJECT_ROOT / "scripts" / "run-script-review-loop.mjs"


def citation() -> dict[str, str]:
    return {
        "url": "https://example.com/aura-2",
        "source_id": "voice-ai-news",
        "title": "Aura-2 improves voice agent latency",
    }


def section(section_id: str, narration: str) -> dict[str, Any]:
    return {
        "section_id": section_id,
        "story_id": "story_42",
        "section_type": "context",
        "headline": "Aura-2",
        "narration": narration,
        "claims_ref": ["story_42_fact_1"],
        "citations": [citation()],
    }


def script_payload() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "script_id": "script_mvp_v4_latest",
        "language": "vi",
        "target_duration_sec": 100,
        "hook": "Aura-2 giảm độ trễ hội thoại.",
        "sections": [
            section("section_1", "Aura-2 giảm endpointing latency xuống 300 mili giây."),
            section("section_2", "Điều này giúp voice agent phản hồi tự nhiên hơn."),
        ],
        "closing": "Đây là thay đổi đáng chú ý cho voice agent.",
        "source_links": ["https://example.com/aura-2"],
        "claim_mappings": [
            {
                "claim_id": "story_42_fact_1",
                "fact_id": "fact_1",
                "citation_ids": ["citation_1"],
            }
        ],
    }


def story_brief_payload() -> dict[str, Any]:
    return {
        "story_brief_id": "story_42_brief",
        "article_id": 42,
        "main_event": {
            "fact_id": "fact_1",
            "text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
            "citations": ["citation_1"],
        },
        "citations": [
            {
                "citation_id": "citation_1",
                "url": "https://example.com/aura-2",
                "content_chunk_id": "chunk_1",
                "evidence_text": "Aura-2 reduces endpointing latency to 300 milliseconds.",
            }
        ],
    }


def grounding_report_payload() -> dict[str, Any]:
    def stable_hash(value: Any) -> str:
        serialized = json.dumps(value, sort_keys=True, separators=(",", ":"))
        return f"sha256:{hashlib.sha256(serialized.encode()).hexdigest()}"

    story_brief = story_brief_payload()
    ranked_stories = ranked_stories_payload()
    return {
        "schema_version": 1,
        "grounding_report_id": "grounding-story_42_brief",
        "story_brief_id": "story_42_brief",
        "story_brief_hash": stable_hash(story_brief),
        "source_article_hash": stable_hash(ranked_stories["stories"][0]),
        "status": "valid",
        "attempt": 1,
        "batch_size": 1,
        "results": [
            {
                "fact_id": "fact_1",
                "citation_id": "citation_1",
                "decision": "supported",
                "confidence": 0.95,
                "reason": "The cited evidence directly states the latency reduction.",
            }
        ],
        "validation": {
            "schema_valid": True,
            "references_valid": True,
            "all_pairs_supported": True,
        },
    }


def ranked_stories_payload() -> dict[str, Any]:
    return {
        "stories": [
            {
                "article_id": 42,
                "title": "Aura-2 improves voice agent latency",
                "url": "https://example.com/aura-2",
                "source_id": "voice-ai-news",
                "content_text": (
                    "Aura-2 reduces endpointing latency to 300 milliseconds. "
                    "The faster endpointing supports more natural voice agent conversations."
                ),
            }
        ]
    }


def critique_payload(
    *,
    status: str = "pass",
    round_number: int = 0,
    finding: bool = False,
) -> dict[str, Any]:
    findings = []
    if finding:
        findings.append(
            {
                "finding_id": f"finding_{round_number}_1",
                "section_id": "section_2",
                "category": "specificity",
                "severity": "error",
                "message": "Section is too generic.",
                "source_evidence": ["Aura-2 reduces endpointing latency to 300 milliseconds."],
                "suggested_revision": "Mention the 300 millisecond endpointing latency.",
                "must_fix": True,
            }
        )
    return {
        "schema_version": "1",
        "critique_id": f"critique_script_mvp_v4_latest_round_{round_number}",
        "script_id": "script_mvp_v4_latest",
        "status": status,
        "round": round_number,
        "hard_gates": {"grounding": True, "citation_coverage": True},
        "scores": {
            "hook_quality": 85,
            "specificity": 85,
            "clarity": 85,
            "structure": 85,
            "pacing": 85,
            "repetition": 85,
            "weighted_total": 85,
        },
        "findings": findings,
        "summary": "Script meets the review standard." if not finding else "Revision required.",
        "validation": {"ok": not finding, "errors": []},
    }


class ScriptCriticAgentTests(unittest.TestCase):
    def test_contract_files_and_commands_exist(self) -> None:
        package = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))

        self.assertTrue(SCHEMA_PATH.is_file())
        self.assertTrue(CRITIC_PATH.is_file())
        self.assertTrue(REVISION_PATH.is_file())
        self.assertTrue(REVIEW_LOOP_PATH.is_file())
        self.assertEqual(
            "node scripts/run-script-review-loop.mjs --output data/script-drafts/latest.json",
            package["scripts"]["mvp:v4:critique-script"],
        )
        self.assertEqual(
            "node scripts/run-script-review-loop.mjs",
            package["scripts"]["mvp:v4:review-script"],
        )
        self.assertIn(
            "temperature: 0",
            CRITIC_PATH.read_text(encoding="utf-8"),
        )

    def test_critique_schema_accepts_valid_pass_result(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        errors = list(Draft202012Validator(schema).iter_errors(critique_payload()))

        self.assertEqual([], errors)

    def test_script_draft_schema_requires_claim_mappings(self) -> None:
        schema = json.loads(SCRIPT_DRAFT_SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        old_script = script_payload()
        old_script.pop("claim_mappings")

        self.assertEqual([], list(validator.iter_errors(script_payload())))
        self.assertTrue(list(validator.iter_errors(old_script)))

    def test_claim_grounding_policy_rejects_unknown_claim_mapping(self) -> None:
        payload = {
            "script": script_payload(),
            "storyBrief": story_brief_payload(),
            "groundingReport": grounding_report_payload(),
        }
        payload["script"]["sections"][1]["claims_ref"] = ["invented_claim"]
        result = self.run_node_json(
            "import {validateClaimGrounding} from './scripts/lib/claim-grounding-policy.mjs';"
            f"console.log(JSON.stringify(validateClaimGrounding({json.dumps(payload)})));"
        )

        self.assertFalse(result["ok"])
        self.assertTrue(any(finding["category"] == "grounding" for finding in result["findings"]))

    def test_claim_grounding_policy_accepts_supported_fact_citation_pair(self) -> None:
        payload = {
            "script": script_payload(),
            "storyBrief": story_brief_payload(),
            "groundingReport": grounding_report_payload(),
        }
        result = self.run_node_json(
            "import {validateClaimGrounding} from './scripts/lib/claim-grounding-policy.mjs';"
            f"console.log(JSON.stringify(validateClaimGrounding({json.dumps(payload)})));"
        )

        self.assertTrue(result["ok"])
        self.assertEqual([], result["findings"])

    def test_critic_scoring_policy_recalculates_weighted_total(self) -> None:
        result = self.run_node_json(
            "import {applyDeterministicScoring} from './scripts/lib/critic-scoring-policy.mjs';"
            "const critique={scores:{hook_quality:0,specificity:0,clarity:0,structure:0,"
            "pacing:0,repetition:0,weighted_total:100},findings:[]};"
            "console.log(JSON.stringify(applyDeterministicScoring(critique)));"
        )

        self.assertEqual(0, result["scores"]["weighted_total"])
        self.assertTrue(
            any(finding["category"] == "scoring_consistency" for finding in result["findings"])
        )

    def test_retry_policy_retries_only_retryable_errors(self) -> None:
        result = self.run_node_json(
            "import {isRetryableLlmError,withLlmRetries} from './scripts/lib/llm-retry-policy.mjs';"
            "let transientAttempts=0;"
            "try{await withLlmRetries(async()=>{transientAttempts+=1;"
            "throw Object.assign(new Error('busy'),{status:429});},{maxRetries:2});}catch{}"
            "let authAttempts=0;"
            "try{await withLlmRetries(async()=>{authAttempts+=1;"
            "throw Object.assign(new Error('auth'),{status:401});},{maxRetries:2});}catch{}"
            "console.log(JSON.stringify({transientAttempts,authAttempts,"
            "retry429:isRetryableLlmError(Object.assign(new Error('busy'),{status:429})),"
            "retry401:isRetryableLlmError(Object.assign(new Error('auth'),{status:401}))}));"
        )

        self.assertEqual(3, result["transientAttempts"])
        self.assertEqual(1, result["authAttempts"])
        self.assertTrue(result["retry429"])
        self.assertFalse(result["retry401"])

    def test_failure_artifacts_store_each_attempt_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            payload = {
                "root": temp_dir,
                "runId": "critic-run",
                "agent": "script_critic",
                "itemId": "script_42",
                "model": "gpt-test",
                "promptInput": {"task": "review"},
                "attempts": [
                    {
                        "attempt": 1,
                        "rawResponse": {"bad": True},
                        "validationErrors": ["invalid schema"],
                    }
                ],
                "finalError": "invalid schema",
            }
            result = self.run_node_json(
                "import {writeLlmFailureArtifacts} from './scripts/lib/llm-failure-artifacts.mjs';"
                f"console.log(JSON.stringify(writeLlmFailureArtifacts({json.dumps(payload)})));"
            )
            attempt = json.loads(Path(result["attemptPaths"][0]).read_text(encoding="utf-8"))
            summary = json.loads(Path(result["summaryPath"]).read_text(encoding="utf-8"))

        self.assertEqual(["invalid schema"], attempt["validation_errors"])
        self.assertEqual("failed", summary["status"])
        self.assertEqual(1, summary["attempt_count"])

    def test_critic_fails_hard_gate_when_script_section_has_no_citation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            script = script_payload()
            script["sections"][1]["citations"] = []
            result = self.run_critic(temp, script, critique_payload())

        self.assertEqual(1, result.returncode)
        self.assertIn("citation", result.stderr.lower())

    def test_critic_rejects_stale_grounding_report_identity(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            grounding_report = grounding_report_payload()
            grounding_report["story_brief_id"] = "different_brief"
            result = self.run_critic(
                temp,
                script_payload(),
                critique_payload(),
                grounding_report=grounding_report,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("story_brief_id", result.stderr)

    def test_critic_normalizes_wrapped_llm_score_response(self) -> None:
        wrapped_response = {
            "scriptCritique": {
                "hook_quality": 88,
                "specificity": 90,
                "clarity": 87,
                "structure": 86,
                "pacing": 85,
                "repetition": 84,
                "weighted_total": 87,
                "validation": {
                    "grounding_coverage": "valid",
                    "citation_coverage": "valid",
                },
            }
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            result = self.run_critic(temp, script_payload(), wrapped_response)
            output = json.loads((temp / "critique.json").read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("pass", output["status"])
        self.assertEqual("critique_script_mvp_v4_latest_round_0", output["critique_id"])
        self.assertEqual(87, output["scores"]["weighted_total"])
        self.assertEqual([], output["findings"])

    def test_critic_uses_deterministic_gates_when_llm_returns_scores_only(self) -> None:
        score_only_response = {
            "hook_quality": 90,
            "specificity": 90,
            "clarity": 90,
            "structure": 90,
            "pacing": 90,
            "repetition": 90,
            "total_score": 90,
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            result = self.run_critic(temp, script_payload(), score_only_response)
            output = json.loads((temp / "critique.json").read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual({"grounding": True, "citation_coverage": True}, output["hard_gates"])
        self.assertEqual(90, output["scores"]["weighted_total"])
        self.assertFalse(any(finding["category"] == "scoring_consistency" for finding in output["findings"]))

    def test_quality_revision_writes_actionable_findings_without_technical_failure(self) -> None:
        quality_revision_response = {
            "hook_quality": 65,
            "specificity": 85,
            "clarity": 80,
            "structure": 70,
            "pacing": 75,
            "repetition": 60,
            "weighted_total": 73.25,
            "gates": {"grounding": True, "citation_coverage": True},
            "comments": {
                "hook_quality": "The hook should be more compelling.",
                "structure": "Transitions between sections should be smoother.",
                "pacing": "Some sections are too dense.",
                "repetition": "Some ideas are repeated.",
            },
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            result = self.run_critic(temp, script_payload(), quality_revision_response)
            output = json.loads((temp / "critique.json").read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("revision_required", output["status"])
        self.assertTrue(output["hard_gates"]["grounding"])
        self.assertTrue(output["hard_gates"]["citation_coverage"])
        self.assertTrue(any(finding["category"] == "hook_quality" for finding in output["findings"]))
        self.assertTrue(all(finding["must_fix"] for finding in output["findings"]))

    def test_critic_normalizes_error_notes_to_findings_with_real_section_ids(self) -> None:
        response = {
            "hook_quality": 60,
            "specificity": 80,
            "clarity": 75,
            "structure": 85,
            "pacing": 70,
            "repetition": 20,
            "total_score": 71,
            "error_notes": [
                "The hook is generic and needs a stronger lead-in.",
                "Some sections repeat the same idea.",
                "Technical jargon should be clearer.",
            ],
            "grounding": {"status": "valid"},
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            result = self.run_critic(temp, script_payload(), response)
            output = json.loads((temp / "critique.json").read_text(encoding="utf-8"))

        section_ids = {section["section_id"] for section in script_payload()["sections"]}
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(3, len(output["findings"]))
        self.assertTrue(all(finding["section_id"] in section_ids for finding in output["findings"]))
        self.assertIn("hook_quality", {finding["category"] for finding in output["findings"]})
        self.assertIn("repetition", {finding["category"] for finding in output["findings"]})
        self.assertIn("clarity", {finding["category"] for finding in output["findings"]})

    def test_critic_creates_findings_when_llm_returns_only_low_scores(self) -> None:
        response = {
            "hook_quality": 75,
            "specificity": 85,
            "clarity": 80,
            "structure": 70,
            "pacing": 90,
            "repetition": 60,
            "weighted_total": 79,
            "grounds": {"valid": True, "citation_coverage": True},
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            result = self.run_critic(temp, script_payload(), response)
            output = json.loads((temp / "critique.json").read_text(encoding="utf-8"))

        categories = {finding["category"] for finding in output["findings"]}
        section_ids = {section["section_id"] for section in script_payload()["sections"]}
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual({"hook_quality", "structure", "repetition"}, categories)
        self.assertTrue(all(finding["section_id"] in section_ids for finding in output["findings"]))

    def test_targeted_revision_only_changes_flagged_section(self) -> None:
        revised = script_payload()
        revised["sections"][1]["narration"] = (
            "Aura-2 giảm endpointing latency xuống 300 mili giây để voice agent phản hồi nhanh hơn."
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            original_path = temp / "original.json"
            critique_path = temp / "critique.json"
            response_path = temp / "response.json"
            output_path = temp / "revised.json"
            original_path.write_text(json.dumps(script_payload()), encoding="utf-8")
            critique_path.write_text(
                json.dumps(critique_payload(status="revision_required", finding=True)),
                encoding="utf-8",
            )
            response_path.write_text(json.dumps(revised), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(REVISION_PATH),
                    "--script",
                    str(original_path),
                    "--critique",
                    str(critique_path),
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
        self.assertEqual(script_payload()["sections"][0], output["sections"][0])
        self.assertNotEqual(script_payload()["sections"][1]["narration"], output["sections"][1]["narration"])
        self.assertEqual("section_2", output["sections"][1]["section_id"])

    def test_global_quality_findings_target_all_script_sections(self) -> None:
        critique = critique_payload(status="revision_required")
        critique["findings"] = [
            {
                "finding_id": "finding_structure",
                "section_id": "section_2",
                "category": "structure",
                "severity": "error",
                "message": "The whole script structure needs improvement.",
                "source_evidence": [],
                "suggested_revision": "Improve the narrative flow.",
                "must_fix": True,
            }
        ]
        result = self.run_node_json(
            "import {revisionTargetSectionIds} from './scripts/lib/script-critic.mjs';"
            f"const script={json.dumps(script_payload())};"
            f"const critique={json.dumps(critique)};"
            "console.log(JSON.stringify({ids:revisionTargetSectionIds({script,critique})}));"
        )

        self.assertEqual(["section_1", "section_2"], result["ids"])

    def test_pacing_finding_targets_only_the_identified_dense_section(self) -> None:
        critique = critique_payload(status="revision_required")
        critique["findings"] = [
            {
                "finding_id": "finding_pacing",
                "section_id": "section_2",
                "category": "pacing",
                "severity": "error",
                "message": "This section is too dense.",
                "source_evidence": [],
                "suggested_revision": "Make this section more concise.",
                "must_fix": True,
            }
        ]
        result = self.run_node_json(
            "import {revisionTargetSectionIds} from './scripts/lib/script-critic.mjs';"
            f"const script={json.dumps(script_payload())};"
            f"const critique={json.dumps(critique)};"
            "console.log(JSON.stringify({ids:revisionTargetSectionIds({script,critique})}));"
        )

        self.assertEqual(["section_2"], result["ids"])

    def test_revision_prompt_bounds_ranked_article_context(self) -> None:
        ranked_stories = ranked_stories_payload()
        ranked_stories["stories"][0]["content_text"] = "voice evidence " * 1000
        payload = {
            "script": script_payload(),
            "critique": critique_payload(status="revision_required", finding=True),
            "storyBrief": story_brief_payload(),
            "groundingReport": grounding_report_payload(),
            "rankedStories": ranked_stories,
        }
        result = self.run_node_json(
            "import {buildRevisionPromptInput} from './scripts/revise-script-draft-llm.mjs';"
            f"const payload={json.dumps(payload)};"
            "const result=buildRevisionPromptInput(payload);"
            "console.log(JSON.stringify({contentLength:result.ranked_story.content_text.length,"
            "groundingKeys:Object.keys(result.grounding_report).sort()}));"
        )

        self.assertLessEqual(result["contentLength"], 12000)
        self.assertEqual(
            ["results", "status", "story_brief_id", "validation"],
            result["groundingKeys"],
        )

    def test_revision_normalizer_preserves_sections_omitted_by_llm(self) -> None:
        proposed = script_payload()
        proposed["sections"] = proposed["sections"][:1]
        payload = {"original": script_payload(), "proposed": proposed}
        result = self.run_node_json(
            "import {normalizeRevisionSourceLocks} from './scripts/revise-script-draft-llm.mjs';"
            f"const payload={json.dumps(payload)};"
            "const normalized=normalizeRevisionSourceLocks(payload);"
            "console.log(JSON.stringify({ids:normalized.sections.map((section)=>section.section_id)}));"
        )

        self.assertEqual(["section_1", "section_2"], result["ids"])

    def test_holistic_revision_may_remove_redundant_sections(self) -> None:
        proposed = script_payload()
        proposed["sections"] = proposed["sections"][:1]
        critique = critique_payload(status="revision_required")
        critique["findings"] = [
            {
                "finding_id": "finding_repetition",
                "section_id": "section_2",
                "category": "repetition",
                "severity": "error",
                "message": "Remove repeated ideas.",
                "source_evidence": [],
                "suggested_revision": "Remove redundant sections.",
                "must_fix": True,
            }
        ]
        payload = {"original": script_payload(), "proposed": proposed, "critique": critique}
        result = self.run_node_json(
            "import {normalizeRevisionSourceLocks} from './scripts/revise-script-draft-llm.mjs';"
            f"const payload={json.dumps(payload)};"
            "const normalized=normalizeRevisionSourceLocks(payload);"
            "console.log(JSON.stringify({ids:normalized.sections.map((section)=>section.section_id)}));"
        )

        self.assertEqual(["section_1"], result["ids"])

    def test_holistic_revision_restores_missing_beats_when_overcompressed(self) -> None:
        original = script_payload()
        original["sections"] = [
            section(f"section_{index}", f"Distinct sourced beat {index}.")
            for index in range(1, 13)
        ]
        proposed = json.loads(json.dumps(original))
        proposed["sections"] = proposed["sections"][:7]
        critique = critique_payload(status="revision_required")
        critique["findings"] = [
            {
                "finding_id": "finding_repetition",
                "section_id": "section_2",
                "category": "repetition",
                "severity": "error",
                "message": "Remove repeated ideas without collapsing the story.",
                "source_evidence": [],
                "suggested_revision": "Keep enough narrative beats for the script.",
                "must_fix": True,
            }
        ]
        payload = {"original": original, "proposed": proposed, "critique": critique}
        result = self.run_node_json(
            "import {normalizeRevisionSourceLocks,validateRevisionQualityEnvelope} "
            "from './scripts/revise-script-draft-llm.mjs';"
            f"const payload={json.dumps(payload)};"
            "const normalized=normalizeRevisionSourceLocks(payload);"
            "console.log(JSON.stringify({count:normalized.sections.length,"
            "ids:normalized.sections.map((section)=>section.section_id),"
            "envelope:validateRevisionQualityEnvelope({"
            "original:payload.original,proposed:normalized,critique:payload.critique})}));"
        )

        self.assertEqual(10, result["count"])
        self.assertEqual("section_10", result["ids"][-1])
        self.assertTrue(result["envelope"]["ok"])

    def test_targeted_revision_accepts_script_wrapper(self) -> None:
        revised = script_payload()
        revised["sections"][1]["narration"] = "A clearer revision grounded in 300 milliseconds."

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            original_path = temp / "original.json"
            critique_path = temp / "critique.json"
            response_path = temp / "response.json"
            output_path = temp / "revised.json"
            original_path.write_text(json.dumps(script_payload()), encoding="utf-8")
            critique_path.write_text(
                json.dumps(critique_payload(status="revision_required", finding=True)),
                encoding="utf-8",
            )
            response_path.write_text(json.dumps({"script": revised}), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(REVISION_PATH),
                    "--script",
                    str(original_path),
                    "--critique",
                    str(critique_path),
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

    def test_revision_normalizes_changed_source_lock_back_to_original(self) -> None:
        revised = script_payload()
        revised["sections"][1]["claims_ref"] = ["invented_claim"]

        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            original_path = temp / "original.json"
            critique_path = temp / "critique.json"
            response_path = temp / "response.json"
            original_path.write_text(json.dumps(script_payload()), encoding="utf-8")
            critique_path.write_text(
                json.dumps(critique_payload(status="revision_required", finding=True)),
                encoding="utf-8",
            )
            response_path.write_text(json.dumps(revised), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(REVISION_PATH),
                    "--script",
                    str(original_path),
                    "--critique",
                    str(critique_path),
                    "--response-file",
                    str(response_path),
                    "--output",
                    str(temp / "revised.json"),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            output = json.loads((temp / "revised.json").read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(
            script_payload()["sections"][1]["claims_ref"],
            output["sections"][1]["claims_ref"],
        )

    def test_revision_allows_narrowing_claim_refs_to_existing_claims(self) -> None:
        original = script_payload()
        original["sections"][1]["claims_ref"] = ["story_42_fact_1", "story_42_fact_2"]
        proposed = json.loads(json.dumps(original))
        proposed["sections"][1]["claims_ref"] = ["story_42_fact_2"]
        critique = critique_payload(status="revision_required")
        critique["findings"] = [
            {
                "finding_id": "finding_repetition",
                "section_id": "section_2",
                "category": "repetition",
                "severity": "error",
                "message": "Claims are repeated.",
                "source_evidence": [],
                "suggested_revision": "Keep only the claim narrated by each section.",
                "must_fix": True,
            }
        ]
        payload = {"original": original, "proposed": proposed, "critique": critique}
        result = self.run_node_json(
            "import {normalizeRevisionSourceLocks} from './scripts/revise-script-draft-llm.mjs';"
            f"const payload={json.dumps(payload)};"
            "const normalized=normalizeRevisionSourceLocks(payload);"
            "console.log(JSON.stringify({claims:normalized.sections[1].claims_ref}));"
        )

        self.assertEqual(["story_42_fact_2"], result["claims"])

    def test_revision_quality_envelope_rejects_overlong_revised_sections(self) -> None:
        original = script_payload()
        proposed = json.loads(json.dumps(original))
        proposed["sections"][1]["narration"] = " ".join(["Đoạn giải thích này quá dài"] * 20)
        critique = critique_payload(status="revision_required")
        critique["findings"] = [
            {
                "finding_id": "finding_pacing",
                "section_id": "section_2",
                "category": "pacing",
                "severity": "error",
                "message": "This section is too dense.",
                "source_evidence": [],
                "suggested_revision": "Make this section concise enough for narration.",
                "must_fix": True,
            }
        ]
        payload = {"original": original, "proposed": proposed, "critique": critique}
        result = self.run_node_json(
            "import {validateRevisionQualityEnvelope} from './scripts/revise-script-draft-llm.mjs';"
            f"const payload={json.dumps(payload)};"
            "console.log(JSON.stringify(validateRevisionQualityEnvelope(payload)));"
        )

        self.assertFalse(result["ok"])
        self.assertTrue(any("narration" in error for error in result["errors"]))

    def test_revision_quality_envelope_rejects_overcompressed_holistic_revision(self) -> None:
        original = script_payload()
        original["sections"] = [
            section(f"section_{index}", f"Distinct sourced beat {index}.")
            for index in range(1, 7)
        ]
        proposed = json.loads(json.dumps(original))
        proposed["sections"] = proposed["sections"][:3]
        critique = critique_payload(status="revision_required")
        critique["findings"] = [
            {
                "finding_id": "finding_repetition",
                "section_id": "section_2",
                "category": "repetition",
                "severity": "error",
                "message": "Remove repeated ideas without collapsing the story.",
                "source_evidence": [],
                "suggested_revision": "Keep enough narrative beats for the script.",
                "must_fix": True,
            }
        ]
        payload = {"original": original, "proposed": proposed, "critique": critique}
        result = self.run_node_json(
            "import {validateRevisionQualityEnvelope} from './scripts/revise-script-draft-llm.mjs';"
            f"const payload={json.dumps(payload)};"
            "console.log(JSON.stringify(validateRevisionQualityEnvelope(payload)));"
        )

        self.assertFalse(result["ok"])
        self.assertTrue(any("at least" in error for error in result["errors"]))

    def test_revision_quality_envelope_rejects_lost_claim_coverage(self) -> None:
        original = script_payload()
        original["sections"][0]["claims_ref"] = ["story_42_fact_1"]
        original["sections"][1]["claims_ref"] = ["story_42_fact_2"]
        proposed = json.loads(json.dumps(original))
        proposed["sections"][1]["claims_ref"] = ["story_42_fact_1"]
        critique = critique_payload(status="revision_required")
        critique["findings"] = [
            {
                "finding_id": "finding_repetition",
                "section_id": "section_2",
                "category": "repetition",
                "severity": "error",
                "message": "Remove repeated ideas without dropping sourced details.",
                "source_evidence": [],
                "suggested_revision": "Keep every original claim represented somewhere.",
                "must_fix": True,
            }
        ]
        payload = {"original": original, "proposed": proposed, "critique": critique}
        result = self.run_node_json(
            "import {validateRevisionQualityEnvelope} from './scripts/revise-script-draft-llm.mjs';"
            f"const payload={json.dumps(payload)};"
            "console.log(JSON.stringify(validateRevisionQualityEnvelope(payload)));"
        )

        self.assertFalse(result["ok"])
        self.assertTrue(any("claim coverage" in error for error in result["errors"]))

    def test_source_lock_revision_errors_are_not_retryable(self) -> None:
        result = self.run_node_json(
            "import {SourceLockViolationError} from './scripts/lib/script-critic.mjs';"
            "import {isRetryableLlmError,withLlmRetries} from './scripts/lib/llm-retry-policy.mjs';"
            "let attempts=0;"
            "try{await withLlmRetries(async()=>{attempts+=1;"
            "throw new SourceLockViolationError('claims_ref locked');},{maxRetries:2});}catch(error){"
            "console.log(JSON.stringify({attempts,retryable:isRetryableLlmError(error),name:error.name}));}"
        )

        self.assertEqual(1, result["attempts"])
        self.assertFalse(result["retryable"])
        self.assertEqual("SourceLockViolationError", result["name"])

    def test_revision_parse_failure_artifact_keeps_raw_response(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            original_path = temp / "original.json"
            critique_path = temp / "critique.json"
            response_path = temp / "response.json"
            llm_run_root = temp / "llm-runs"
            original_path.write_text(json.dumps(script_payload()), encoding="utf-8")
            critique_path.write_text(
                json.dumps(critique_payload(status="revision_required", finding=True)),
                encoding="utf-8",
            )
            response_path.write_text(json.dumps({"output_text": "{not json"}), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(REVISION_PATH),
                    "--script",
                    str(original_path),
                    "--critique",
                    str(critique_path),
                    "--response-file",
                    str(response_path),
                    "--output",
                    str(temp / "revised.json"),
                    "--llm-run-root",
                    str(llm_run_root),
                    "--llm-run-id",
                    "revision-parse-fail",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            summary = json.loads(
                (
                    llm_run_root
                    / "revision-parse-fail"
                    / "script_critic"
                    / "script_mvp_v4_latest_revision_1-failure-summary.json"
                ).read_text(encoding="utf-8")
            )
            attempt = json.loads(Path(summary["attempt_paths"][0]).read_text(encoding="utf-8"))

        self.assertEqual(1, result.returncode)
        self.assertEqual({"output_text": "{not json"}, attempt["raw_response"])

    def test_technical_operation_retries_at_most_twice(self) -> None:
        result = subprocess.run(
            [
                "node",
                "--input-type=module",
                "-e",
                (
                    "import {withTechnicalRetries} from './scripts/generate-script-critique-llm.mjs';"
                    "let attempts=0;"
                    "try {await withTechnicalRetries(async()=>{attempts+=1;"
                    "throw Object.assign(new Error('busy'),{status:429})},2);}"
                    "catch {console.log(attempts)}"
                ),
            ],
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("3", result.stdout.strip())

    def test_review_loop_warns_after_two_quality_revision_rounds(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            script_path = temp / "script.json"
            brief_path = temp / "brief.json"
            grounding_path = temp / "grounding.json"
            ranked_path = temp / "ranked.json"
            critique_files = []
            revision_files = []
            script_path.write_text(json.dumps(script_payload()), encoding="utf-8")
            brief_path.write_text(json.dumps(story_brief_payload()), encoding="utf-8")
            grounding_path.write_text(json.dumps(grounding_report_payload()), encoding="utf-8")
            ranked_path.write_text(json.dumps(ranked_stories_payload()), encoding="utf-8")
            for round_number in range(3):
                path = temp / f"critique-{round_number}.json"
                path.write_text(
                    json.dumps(
                        critique_payload(
                            status="revision_required",
                            round_number=round_number,
                            finding=True,
                        )
                    ),
                    encoding="utf-8",
                )
                critique_files.append(str(path))
            for round_number in range(2):
                revised = script_payload()
                revised["sections"][1]["narration"] = f"Revision round {round_number + 1} uses 300 milliseconds."
                path = temp / f"revision-{round_number + 1}.json"
                path.write_text(json.dumps(revised), encoding="utf-8")
                revision_files.append(str(path))

            result = subprocess.run(
                [
                    "node",
                    str(REVIEW_LOOP_PATH),
                    "--script",
                    str(script_path),
                    "--story-brief",
                    str(brief_path),
                    "--grounding-report",
                    str(grounding_path),
                    "--ranked-stories",
                    str(ranked_path),
                    "--critique-response-files",
                    ",".join(critique_files),
                    "--revision-response-files",
                    ",".join(revision_files),
                    "--output",
                    str(temp / "approved.json"),
                    "--critique-output",
                    str(temp / "critique-latest.json"),
                    "--history-output",
                    str(temp / "history.json"),
                    "--llm-run-root",
                    str(temp / "llm-runs"),
                    "--llm-run-id",
                    "review-run",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )
            report = json.loads((temp / "critique-latest.json").read_text(encoding="utf-8"))
            history = json.loads((temp / "history.json").read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("manual_review_required", report["status"])
        self.assertEqual(3, len(history["critiques"]))
        self.assertEqual(2, len(history["revisions"]))
        self.assertIn("manual review required", result.stderr)

    def test_review_loop_fails_when_hard_gates_remain_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            script_path = temp / "script.json"
            brief_path = temp / "brief.json"
            grounding_path = temp / "grounding.json"
            ranked_path = temp / "ranked.json"
            critique_path = temp / "critique-hard-gate.json"
            script_path.write_text(json.dumps(script_payload()), encoding="utf-8")
            brief_path.write_text(json.dumps(story_brief_payload()), encoding="utf-8")
            grounding_path.write_text(json.dumps(grounding_report_payload()), encoding="utf-8")
            ranked_path.write_text(json.dumps(ranked_stories_payload()), encoding="utf-8")
            hard_gate_critique = critique_payload(status="revision_required", finding=False)
            hard_gate_critique["hard_gates"] = {"grounding": False, "citation_coverage": True}
            hard_gate_critique["findings"] = [
                {
                    "finding_id": "grounding_1",
                    "section_id": "section_1",
                    "category": "grounding",
                    "severity": "critical",
                    "message": "Unsupported claim.",
                    "source_evidence": [],
                    "suggested_revision": "Remove unsupported claim.",
                    "must_fix": True,
                }
            ]
            critique_path.write_text(json.dumps(hard_gate_critique), encoding="utf-8")

            result = subprocess.run(
                [
                    "node",
                    str(REVIEW_LOOP_PATH),
                    "--script",
                    str(script_path),
                    "--story-brief",
                    str(brief_path),
                    "--grounding-report",
                    str(grounding_path),
                    "--ranked-stories",
                    str(ranked_path),
                    "--critique-response-files",
                    str(critique_path),
                    "--output",
                    str(temp / "approved.json"),
                    "--critique-output",
                    str(temp / "critique-latest.json"),
                    "--history-output",
                    str(temp / "history.json"),
                    "--llm-run-root",
                    str(temp / "llm-runs"),
                    "--llm-run-id",
                    "review-hard-gate",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("hard gate", result.stderr)

    def run_critic(
        self,
        temp: Path,
        script: dict[str, Any],
        response: dict[str, Any],
        grounding_report: dict[str, Any] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        script_path = temp / "script.json"
        brief_path = temp / "brief.json"
        grounding_path = temp / "grounding.json"
        ranked_path = temp / "ranked.json"
        response_path = temp / "response.json"
        output_path = temp / "critique.json"
        script_path.write_text(json.dumps(script), encoding="utf-8")
        brief_path.write_text(json.dumps(story_brief_payload()), encoding="utf-8")
        grounding_path.write_text(json.dumps(grounding_report or grounding_report_payload()), encoding="utf-8")
        ranked_path.write_text(json.dumps(ranked_stories_payload()), encoding="utf-8")
        response_path.write_text(json.dumps(response), encoding="utf-8")
        return subprocess.run(
            [
                "node",
                str(CRITIC_PATH),
                "--script",
                str(script_path),
                "--story-brief",
                str(brief_path),
                "--grounding-report",
                str(grounding_path),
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

    def run_node_json(self, source: str) -> dict[str, Any]:
        result = subprocess.run(
            ["node", "--input-type=module", "-e", source],
            cwd=PROJECT_ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, result.returncode, result.stderr)
        return json.loads(result.stdout)


if __name__ == "__main__":
    unittest.main()
