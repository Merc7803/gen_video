from __future__ import annotations

import base64
import json
import os
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "asset-manifest.schema.json"
GENERATOR_SCRIPT = PROJECT_ROOT / "scripts" / "generate-ai-assets.mjs"


def visual_plan_fixture() -> dict[str, Any]:
    return {
        "schema_version": "1",
        "visual_plan_id": "visual-plan-mvp-v4",
        "scene_plan_id": "scene-plan-mvp-v4",
        "scenes": [
            {
                "scene_id": "scene-1",
                "visual_intent": "Minh họa hệ thống AI giọng nói thời gian thực.",
                "asset_type": "motion_graphic",
                "search_query": "OpenAI logo and product screenshot with a real CEO",
                "source_requirements": {
                    "must_be_from_article": False,
                    "allowed_sources": ["generated_typography"],
                    "avoid_misleading_evidence": True,
                    "requires_source_confirmation": False,
                },
                "fallback_strategy": "Dùng typography về AI giọng nói.",
                "license_metadata": {
                    "license_status": "generated_no_external_asset",
                    "requires_attribution": False,
                    "notes": "Generated visual.",
                },
                "warnings": [],
            }
        ],
        "warnings": [],
    }


def png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + chunk_type
        + data
        + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
    )


def valid_png_base64(width: int = 1024, height: int = 1536) -> str:
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    scanline = b"\x00" + (b"\x20\x40\x80" * width)
    pixels = zlib.compress(scanline * height, level=9)
    payload = signature + png_chunk(b"IHDR", ihdr) + png_chunk(b"IDAT", pixels) + png_chunk(b"IEND", b"")
    return base64.b64encode(payload).decode("ascii")


def truncated_png_base64(width: int = 1024, height: int = 1536) -> str:
    header = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height)
    return base64.b64encode(header + b"\x08\x06\x00\x00\x00").decode("ascii")


def run_generator(
    *,
    input_path: Path,
    output_path: Path,
    asset_root: Path,
    response_dir: Path,
    run_id: str,
    extra_args: list[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    command = [
            "node",
            str(GENERATOR_SCRIPT),
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--asset-root",
            str(asset_root),
            "--provider",
            "fixture",
            "--response-dir",
            str(response_dir),
            "--run-id",
            run_id,
        ]
    command.extend(extra_args or [])
    return subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


class AiAssetGeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(schema)

    def assert_valid_manifest(self, payload: dict[str, Any]) -> None:
        self.assertEqual([], list(self.validator.iter_errors(payload)))

    def test_generates_safe_editorial_asset_and_reuses_cache(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(
            "node scripts/generate-ai-assets.mjs",
            package_json["scripts"]["mvp:v4:generate-assets"],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            first_output = root / "first-manifest.json"
            second_output = root / "second-manifest.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps(
                    {
                        "image_base64": valid_png_base64(),
                        "format": "png",
                        "model": "fixture-image-model",
                        "estimated_cost_usd": 0.01,
                    }
                ),
                encoding="utf-8",
            )

            first_result = run_generator(
                input_path=input_path,
                output_path=first_output,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-first",
            )
            first_manifest = json.loads(first_output.read_text(encoding="utf-8"))
            second_result = run_generator(
                input_path=input_path,
                output_path=second_output,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-second",
            )
            second_manifest = json.loads(second_output.read_text(encoding="utf-8"))
            cache_metadata_path = Path(first_manifest["assets"][0]["cache_path"] + ".metadata.json")
            cache_metadata = json.loads(cache_metadata_path.read_text(encoding="utf-8"))

        self.assertEqual(0, first_result.returncode, first_result.stderr)
        self.assertEqual(0, second_result.returncode, second_result.stderr)
        self.assert_valid_manifest(first_manifest)
        self.assert_valid_manifest(second_manifest)
        self.assertEqual("generated", first_manifest["assets"][0]["status"])
        self.assertEqual("cached", second_manifest["assets"][0]["status"])
        self.assertEqual("approved", cache_metadata["vision_status"])
        self.assertEqual(first_manifest["assets"][0]["checksum_sha256"], cache_metadata["checksum_sha256"])
        sanitized_prompt = first_manifest["assets"][0]["sanitized_prompt"].lower()
        self.assertIn("editorial", sanitized_prompt)
        self.assertIn("do not depict real people", sanitized_prompt)
        self.assertIn("do not reproduce logos", sanitized_prompt)
        self.assertTrue(first_manifest["assets"][0]["ai_generated"])

    def test_provider_failure_creates_svg_fallback_without_failing_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps({"error": "provider refused prompt"}),
                encoding="utf-8",
            )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-fallback",
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))
            fallback_path = Path(manifest["assets"][0]["local_path"])
            fallback_exists = fallback_path.exists()

        self.assertEqual(0, result.returncode, result.stderr)
        self.assert_valid_manifest(manifest)
        self.assertEqual("fallback", manifest["assets"][0]["status"])
        self.assertEqual("code_fallback", manifest["assets"][0]["generation_method"])
        self.assertEqual("svg", manifest["assets"][0]["format"])
        self.assertFalse(manifest["assets"][0]["ai_generated"])
        self.assertTrue(fallback_exists)
        self.assertGreaterEqual(manifest["summary"]["retry_count"], 1)
        self.assertTrue(manifest["summary"]["warnings"])

    def test_warns_over_budget_and_removes_expired_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            cache_root = asset_root / "cache"
            cache_root.mkdir(parents=True)
            expired_cache = cache_root / "expired.png"
            expired_cache.write_bytes(base64.b64decode(valid_png_base64()))
            old_timestamp = 1_700_000_000
            os.utime(expired_cache, (old_timestamp, old_timestamp))
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps(
                    {
                        "image_base64": valid_png_base64(),
                        "format": "png",
                        "estimated_cost_usd": 0.02,
                    }
                ),
                encoding="utf-8",
            )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-budget",
                extra_args=["--budget-usd", "0.01", "--cache-retention-days", "30"],
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))
            expired_cache_exists = expired_cache.exists()

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse(expired_cache_exists)
        self.assertTrue(
            any("budget" in warning.lower() for warning in manifest["summary"]["warnings"])
        )
        self.assertEqual(1, manifest["summary"]["generated"])

    def test_retries_refused_prompt_with_simplified_safe_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1-attempt-0.json").write_text(
                json.dumps({"error": "provider refused prompt"}),
                encoding="utf-8",
            )
            (response_dir / "scene-1-attempt-1.json").write_text(
                json.dumps({"image_base64": valid_png_base64(), "format": "png"}),
                encoding="utf-8",
            )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-safe-retry",
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        asset = manifest["assets"][0]
        self.assertEqual("generated", asset["status"])
        self.assertEqual(1, asset["retry_count"])
        self.assertNotEqual(asset["prompt"], asset["sanitized_prompt"])
        self.assertIn("abstract editorial", asset["sanitized_prompt"].lower())

    def test_rejects_truncated_png_before_cache_and_uses_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps({"image_base64": truncated_png_base64(), "format": "png"}),
                encoding="utf-8",
            )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-corrupt",
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("fallback", manifest["assets"][0]["status"])
        self.assertIn("decode", " ".join(manifest["summary"]["warnings"]).lower())

    def test_budget_exhaustion_stops_api_calls_and_falls_back(self) -> None:
        plan = visual_plan_fixture()
        plan["scenes"].append(
            {
                **plan["scenes"][0],
                "scene_id": "scene-2",
                "visual_intent": "Second voice AI scene.",
            }
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(plan), encoding="utf-8")
            for scene_id in ("scene-1", "scene-2"):
                (response_dir / f"{scene_id}.json").write_text(
                    json.dumps({"image_base64": valid_png_base64(), "format": "png"}),
                    encoding="utf-8",
                )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-budget-stop",
                extra_args=[
                    "--budget-usd",
                    "0.012",
                    "--image-estimated-cost-usd",
                    "0.01",
                ],
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(1, manifest["summary"]["request_count"])
        self.assertEqual(1, manifest["summary"]["fallback_due_to_budget"])
        self.assertEqual(1, manifest["summary"]["fallback"])
        self.assertEqual(0.2, manifest["summary"]["budget_safety_margin"])

    def test_budget_safety_margin_blocks_call_before_limit_is_exactly_reached(self) -> None:
        plan = visual_plan_fixture()
        plan["scenes"].append(
            {
                **plan["scenes"][0],
                "scene_id": "scene-2",
                "visual_intent": "Different second voice AI illustration.",
            }
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(plan), encoding="utf-8")
            for scene_id in ("scene-1", "scene-2"):
                (response_dir / f"{scene_id}.json").write_text(
                    json.dumps({"image_base64": valid_png_base64(), "format": "png"}),
                    encoding="utf-8",
                )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-budget-margin",
                extra_args=[
                    "--budget-usd",
                    "0.02",
                    "--image-estimated-cost-usd",
                    "0.01",
                ],
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(1, manifest["summary"]["request_count"])
        self.assertEqual(1, manifest["summary"]["fallback_due_to_budget"])

    def test_duplicate_prompt_hash_is_generated_once_and_reused_within_run(self) -> None:
        plan = visual_plan_fixture()
        plan["scenes"].append({**plan["scenes"][0], "scene_id": "scene-2"})
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(plan), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps({"image_base64": valid_png_base64(), "format": "png"}),
                encoding="utf-8",
            )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-dedupe",
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(1, manifest["summary"]["request_count"])
        self.assertEqual(1, manifest["summary"]["generated"])
        self.assertEqual(1, manifest["summary"]["cached"])
        self.assertEqual(
            manifest["assets"][0]["checksum_sha256"],
            manifest["assets"][1]["checksum_sha256"],
        )

    def test_non_retryable_provider_error_falls_back_without_retry(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps({"error": "invalid API key", "retryable": False}),
                encoding="utf-8",
            )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-non-retryable",
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(1, manifest["summary"]["request_count"])
        self.assertEqual(0, manifest["summary"]["retry_count"])
        self.assertEqual("fallback", manifest["assets"][0]["status"])

    def test_vision_rejection_retries_then_falls_back(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            vision_dir = root / "vision"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            vision_dir.mkdir()
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps({"image_base64": valid_png_base64(), "format": "png"}),
                encoding="utf-8",
            )
            for attempt in range(3):
                (vision_dir / f"scene-1-attempt-{attempt}.json").write_text(
                    json.dumps(
                        {
                            "decision": "rejected",
                            "flags": ["logo_or_trademark"],
                            "reason": "Logo detected.",
                            "confidence": 0.99,
                        }
                    ),
                    encoding="utf-8",
                )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-vision-reject",
                extra_args=[
                    "--vision-provider",
                    "fixture",
                    "--vision-response-dir",
                    str(vision_dir),
                ],
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("fallback", manifest["assets"][0]["status"])
        self.assertEqual("rejected", manifest["assets"][0]["vision_review"]["status"])
        self.assertEqual(3, manifest["summary"]["request_count"])

    def test_malformed_vision_response_retries_then_accepts_valid_response(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            vision_dir = root / "vision"
            asset_root = root / "assets"
            output_path = root / "manifest.json"
            response_dir.mkdir()
            vision_dir.mkdir()
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps({"image_base64": valid_png_base64(), "format": "png"}),
                encoding="utf-8",
            )
            (vision_dir / "scene-1-attempt-0.json").write_text(
                json.dumps({"decision": "approved"}),
                encoding="utf-8",
            )
            (vision_dir / "scene-1-attempt-1.json").write_text(
                json.dumps({"decision": "approved", "flags": [], "reason": "Safe visual."}),
                encoding="utf-8",
            )

            result = run_generator(
                input_path=input_path,
                output_path=output_path,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="asset-run-vision-malformed",
                extra_args=[
                    "--vision-provider",
                    "fixture",
                    "--vision-response-dir",
                    str(vision_dir),
                ],
            )
            manifest = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("generated", manifest["assets"][0]["status"])
        self.assertEqual(2, manifest["assets"][0]["vision_review"]["attempts"])

    def test_cache_without_metadata_is_not_trusted(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            first_output = root / "first.json"
            second_output = root / "second.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps({"image_base64": valid_png_base64(), "format": "png"}),
                encoding="utf-8",
            )
            first = run_generator(
                input_path=input_path,
                output_path=first_output,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="cache-metadata-first",
            )
            first_manifest = json.loads(first_output.read_text(encoding="utf-8"))
            Path(first_manifest["assets"][0]["cache_path"] + ".metadata.json").unlink()
            second = run_generator(
                input_path=input_path,
                output_path=second_output,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="cache-metadata-second",
            )
            second_manifest = json.loads(second_output.read_text(encoding="utf-8"))

        self.assertEqual(0, first.returncode, first.stderr)
        self.assertEqual(0, second.returncode, second.stderr)
        self.assertEqual("generated", second_manifest["assets"][0]["status"])
        self.assertEqual(1, second_manifest["summary"]["request_count"])

    def test_expired_cache_is_vision_reviewed_before_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            input_path = root / "visual-plan.json"
            response_dir = root / "responses"
            asset_root = root / "assets"
            first_output = root / "first.json"
            second_output = root / "second.json"
            response_dir.mkdir()
            input_path.write_text(json.dumps(visual_plan_fixture()), encoding="utf-8")
            (response_dir / "scene-1.json").write_text(
                json.dumps({"image_base64": valid_png_base64(), "format": "png"}),
                encoding="utf-8",
            )
            first = run_generator(
                input_path=input_path,
                output_path=first_output,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="cache-expiry-first",
            )
            first_manifest = json.loads(first_output.read_text(encoding="utf-8"))
            metadata_path = Path(first_manifest["assets"][0]["cache_path"] + ".metadata.json")
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["approval_expires_at"] = "2020-01-01T00:00:00.000Z"
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")

            second = run_generator(
                input_path=input_path,
                output_path=second_output,
                asset_root=asset_root,
                response_dir=response_dir,
                run_id="cache-expiry-second",
            )
            second_manifest = json.loads(second_output.read_text(encoding="utf-8"))

        self.assertEqual(0, first.returncode, first.stderr)
        self.assertEqual(0, second.returncode, second.stderr)
        self.assertEqual("cached", second_manifest["assets"][0]["status"])
        self.assertEqual(1, second_manifest["assets"][0]["vision_review"]["attempts"])
        self.assertEqual(0, second_manifest["summary"]["request_count"])


if __name__ == "__main__":
    unittest.main()
