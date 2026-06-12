from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = PROJECT_ROOT / "scripts" / "build-render-bundle.mjs"
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "render-bundle.schema.json"


def write_json(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


class RenderBundleBuilderTests(unittest.TestCase):
    def test_builds_bundle_with_assets_fallbacks_motion_and_artifact_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            asset_path = root / "scene-1.png"
            asset_path.write_bytes(b"\x89PNG\r\n\x1a\nfixture")
            scene_plan_path = root / "scene-plan.json"
            visual_plan_path = root / "visual-plan.json"
            manifest_path = root / "asset-manifest.json"
            output_path = root / "render-bundle.json"
            public_dir = root / "public-assets"

            write_json(
                scene_plan_path,
                {
                    "scene_plan_id": "scene_plan_1",
                    "script_id": "script_1",
                    "video_format": {"fps": 30},
                    "scenes": [
                        {
                            "scene_id": "scene_1",
                            "start_sec": 0,
                            "end_sec": 5,
                            "subtitle_text": "A factual claim.",
                            "on_screen_text": ["Claim"],
                            "claims_ref": ["claim_1"],
                            "source_card": {
                                "label": "Source",
                                "url": "https://example.com/article",
                            },
                        },
                        {
                            "scene_id": "scene_2",
                            "start_sec": 5,
                            "end_sec": 10,
                            "subtitle_text": "Closing.",
                            "on_screen_text": ["Closing"],
                            "claims_ref": ["claim_2"],
                            "source_card": None,
                        },
                    ],
                },
            )
            write_json(
                visual_plan_path,
                {
                    "visual_plan_id": "visual_plan_1",
                    "scene_plan_id": "scene_plan_1",
                    "scenes": [
                        {
                            "scene_id": "scene_1",
                            "visual_intent": "Show voice waveform",
                            "asset_type": "ai_image",
                            "fallback_strategy": "Use typography",
                        },
                        {
                            "scene_id": "scene_2",
                            "visual_intent": "Show conclusion",
                            "asset_type": "ai_image",
                            "fallback_strategy": "Use typography",
                        },
                    ],
                },
            )
            write_json(
                manifest_path,
                {
                    "run_id": "asset_run_1",
                    "visual_plan_id": "visual_plan_1",
                    "assets": [
                        {
                            "asset_id": "asset_scene_1",
                            "scene_id": "scene_1",
                            "status": "generated",
                            "generation_method": "ai_image",
                            "local_path": str(asset_path),
                            "format": "png",
                            "validation": {"ok": True},
                        },
                        {
                            "asset_id": "asset_scene_2",
                            "scene_id": "scene_2",
                            "status": "failed",
                            "generation_method": "ai_image",
                            "local_path": str(root / "missing.png"),
                            "format": "png",
                            "validation": {"ok": False},
                        },
                    ],
                },
            )
            write_json(root / "story-brief.json", {"story_brief_id": "brief_1"})
            write_json(root / "script.json", {"script_id": "script_1"})
            write_json(root / "critique.json", {"critique_id": "critique_1"})

            result = subprocess.run(
                [
                    "node",
                    str(BUILD_SCRIPT),
                    "--scene-plan",
                    str(scene_plan_path),
                    "--visual-plan",
                    str(visual_plan_path),
                    "--asset-manifest",
                    str(manifest_path),
                    "--story-brief",
                    str(root / "story-brief.json"),
                    "--script-draft",
                    str(root / "script.json"),
                    "--script-critique",
                    str(root / "critique.json"),
                    "--public-assets-dir",
                    str(public_dir),
                    "--output",
                    str(output_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            bundle = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(2, len(bundle["scenes"]))
        self.assertEqual("ai_image", bundle["scenes"][0]["visual"]["type"])
        self.assertTrue(bundle["scenes"][0]["visual"]["public_path"].endswith("scene_1.png"))
        self.assertEqual("typography", bundle["scenes"][1]["visual"]["type"])
        self.assertEqual("bottom_safe", bundle["scenes"][0]["source_card"]["position"])
        self.assertNotEqual(bundle["scenes"][0]["transition"], bundle["scenes"][1]["transition"])
        self.assertNotEqual(bundle["scenes"][0]["motion"], bundle["scenes"][1]["motion"])
        self.assertEqual("brief_1", bundle["artifact_ids"]["story_brief_id"])
        self.assertEqual("script_1", bundle["artifact_ids"]["script_id"])
        self.assertEqual("critique_1", bundle["artifact_ids"]["critique_id"])
        self.assertEqual("scene_plan_1", bundle["artifact_ids"]["scene_plan_id"])
        self.assertEqual("visual_plan_1", bundle["artifact_ids"]["visual_plan_id"])
        self.assertTrue(any("expected 15-22 scenes" in warning for warning in bundle["warnings"]))
        self.assertTrue(any("expected 90-120 seconds" in warning for warning in bundle["warnings"]))
        self.assertTrue(any("scene_2" in warning for warning in bundle["warnings"]))
        self.assertTrue(
            any("scene_2: factual scene is missing source card" in warning for warning in bundle["warnings"])
        )

    def test_render_bundle_schema_accepts_builder_output_shape(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        payload = {
            "schema_version": "1",
            "render_bundle_id": "render_bundle_1",
            "created_at": "2026-06-12T00:00:00.000Z",
            "artifact_ids": {
                "story_brief_id": "brief_1",
                "script_id": "script_1",
                "critique_id": "critique_1",
                "scene_plan_id": "scene_plan_1",
                "visual_plan_id": "visual_plan_1",
                "asset_manifest_run_id": "asset_run_1",
            },
            "video_format": {"fps": 30},
            "scenes": [
                {
                    "scene_id": "scene_1",
                    "start_sec": 0,
                    "end_sec": 5,
                    "narration": "Narration",
                    "subtitle_text": "Subtitle",
                    "on_screen_text": ["Headline"],
                    "claims_ref": [],
                    "visual": {
                        "type": "typography",
                        "intent": "Explain",
                        "fallback_type": "typography",
                    },
                    "source_card": None,
                    "transition": "fade",
                    "motion": "slow_zoom",
                }
            ],
            "warnings": [],
        }

        self.assertEqual([], list(Draft202012Validator(schema).iter_errors(payload)))

    def test_v4_render_export_uses_bundle_and_exports_manifest_metadata(self) -> None:
        export_script = PROJECT_ROOT / "scripts" / "export-mvp-render.mjs"
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            out_dir = root / "render"
            audio_path = root / "voice.mp3"
            srt_path = root / "subtitles.srt"
            bundle_path = root / "render-bundle.json"
            manifest_path = root / "asset-manifest.json"
            ranked_path = root / "ranked.json"
            script_path = root / "script.json"
            audio_path.write_bytes(b"fake mp3")
            srt_path.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n", encoding="utf-8")
            write_json(
                bundle_path,
                {
                    "render_bundle_id": "render_bundle_1",
                    "artifact_ids": {
                        "story_brief_id": "brief_1",
                        "script_id": "script_1",
                        "critique_id": "critique_1",
                        "scene_plan_id": "scene_plan_1",
                        "visual_plan_id": "visual_plan_1",
                        "asset_manifest_run_id": "asset_run_1",
                    },
                    "video_format": {"fps": 30},
                    "duration_sec": 100,
                    "scenes": [],
                    "warnings": ["fixture warning"],
                },
            )
            write_json(manifest_path, {"run_id": "asset_run_1", "assets": []})
            write_json(ranked_path, {"stories": []})
            write_json(script_path, {"script_id": "script_1", "sections": []})

            result = subprocess.run(
                [
                    "node",
                    str(export_script),
                    "--dry-run",
                    "--render-bundle",
                    str(bundle_path),
                    "--asset-manifest",
                    str(manifest_path),
                    "--audio",
                    str(audio_path),
                    "--srt",
                    str(srt_path),
                    "--script-draft",
                    str(script_path),
                    "--ranked-stories",
                    str(ranked_path),
                    "--out-dir",
                    str(out_dir),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            metadata = json.loads((out_dir / "metadata.json").read_text(encoding="utf-8"))
            copied_manifest = out_dir / "asset-manifest.json"
            self.assertTrue(copied_manifest.is_file())

        self.assertIn(str(bundle_path), result.stdout)
        self.assertEqual("render_bundle_1", metadata["render_bundle"]["render_bundle_id"])
        self.assertEqual("brief_1", metadata["inputs"]["story_brief_id"])
        self.assertEqual("critique_1", metadata["inputs"]["critique_id"])
        self.assertEqual("visual_plan_1", metadata["inputs"]["visual_plan_id"])
        self.assertEqual("asset_run_1", metadata["inputs"]["asset_manifest_run_id"])
        self.assertEqual(64, len(metadata["asset_manifest"]["checksum_sha256"]))
        self.assertIn("asset_manifest", metadata["artifacts"])


if __name__ == "__main__":
    unittest.main()
