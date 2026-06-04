from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class RemotionMvpTests(unittest.TestCase):
    def test_package_declares_remotion_scripts_and_dependencies(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))

        scripts = package_json["scripts"]
        self.assertEqual("remotion studio render/remotion/index.ts", scripts["render:preview"])
        self.assertIn("DailyTechNewsShort", scripts["render:video"])

        dependencies = package_json["dependencies"]
        self.assertIn("remotion", dependencies)
        self.assertIn("@remotion/cli", dependencies)
        self.assertIn("react", dependencies)
        self.assertIn("react-dom", dependencies)

    def test_remotion_entrypoint_and_composition_exist(self) -> None:
        render_root = PROJECT_ROOT / "render" / "remotion"

        self.assertTrue((render_root / "index.ts").is_file())
        self.assertTrue((render_root / "Root.tsx").is_file())
        self.assertTrue((render_root / "DailyTechNewsShort.tsx").is_file())

        root_source = (render_root / "Root.tsx").read_text(encoding="utf-8")
        self.assertIn('id="DailyTechNewsShort"', root_source)
        self.assertIn("width={1080}", root_source)
        self.assertIn("height={1920}", root_source)
        self.assertIn("fps={30}", root_source)

    def test_scene_fade_uses_sequence_relative_frames(self) -> None:
        composition_source = (
            PROJECT_ROOT / "render" / "remotion" / "DailyTechNewsShort.tsx"
        ).read_text(encoding="utf-8")

        self.assertIn("interpolate(frame, [0, 24], [0, 1]", composition_source)
        self.assertIn("interpolate(frame, [0, 24], [32, 0]", composition_source)
        self.assertNotIn("[scene.startFrame, scene.startFrame + 24]", composition_source)

    def test_daily_tech_news_short_loads_real_scene_plan_props(self) -> None:
        render_root = PROJECT_ROOT / "render" / "remotion"

        scene_plan_props = render_root / "scenePlanProps.ts"
        self.assertTrue(scene_plan_props.is_file())

        scene_plan_source = scene_plan_props.read_text(encoding="utf-8")
        root_source = (render_root / "Root.tsx").read_text(encoding="utf-8")
        composition_source = (render_root / "DailyTechNewsShort.tsx").read_text(encoding="utf-8")

        self.assertIn("loadScenePlanProps", scene_plan_source)
        self.assertIn("scenePlanToDailyTechNewsShortProps", scene_plan_source)
        self.assertIn("data/scene-plans/latest.json", scene_plan_source)
        self.assertIn("throw new Error", scene_plan_source)
        self.assertIn("source_card", scene_plan_source)
        self.assertIn("subtitle_text", scene_plan_source)
        self.assertIn("loadScenePlanProps", root_source)
        self.assertIn("defaultProps={scenePlanProps}", root_source)
        self.assertIn(
            "durationInFrames={scenePlanDurationInFrames}",
            root_source,
        )
        self.assertIn("DailyTechNewsShortProps", composition_source)
        self.assertNotIn("const demoScenes", composition_source)

    def test_readme_marks_remotion_engine_done(self) -> None:
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("- [x] Chọn core render engine: Remotion", readme)

    def test_package_declares_ffmpeg_encode_backend(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))

        scripts = package_json["scripts"]
        self.assertEqual("remotion compositions render/remotion/index.ts", scripts["render:check"])
        self.assertIn("--codec=h264", scripts["render:video"])
        self.assertIn("data/renders/daily-tech-news-short.mp4", scripts["render:video"])

    def test_readme_marks_ffmpeg_backend_done(self) -> None:
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("- [x] Chọn backend encode: FFmpeg", readme)

    def test_readme_marks_daily_tech_news_short_composition_done(self) -> None:
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("- [x] Tạo composition `DailyTechNewsShort`", readme)


    def test_daily_tech_news_short_supports_burned_in_subtitle_cues(self) -> None:
        render_root = PROJECT_ROOT / "render" / "remotion"

        subtitle_component = render_root / "BurnedInSubtitle.tsx"
        self.assertTrue(subtitle_component.is_file())

        subtitle_source = subtitle_component.read_text(encoding="utf-8")
        types_source = (render_root / "types.ts").read_text(encoding="utf-8")
        default_scenes_source = (render_root / "defaultScenes.ts").read_text(encoding="utf-8")
        composition_source = (render_root / "DailyTechNewsShort.tsx").read_text(encoding="utf-8")
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("export type SubtitleCue", types_source)
        self.assertIn("subtitleCues?: SubtitleCue[]", types_source)
        self.assertIn("startFrame: number", types_source)
        self.assertIn("durationInFrames: number", types_source)
        self.assertIn("text: string", types_source)

        self.assertIn("currentFrame >= cue.startFrame", subtitle_source)
        self.assertIn(
            "currentFrame < cue.startFrame + cue.durationInFrames",
            subtitle_source,
        )
        self.assertIn("subtitleCues={props.subtitleCues}", composition_source)
        self.assertIn("subtitleCues:", default_scenes_source)
        self.assertIn("- [x] Tạo component subtitle burned-in", readme)

    def test_daily_tech_news_short_embeds_mvp_voice_audio(self) -> None:
        render_root = PROJECT_ROOT / "render" / "remotion"

        composition_source = (render_root / "DailyTechNewsShort.tsx").read_text(
            encoding="utf-8"
        )
        types_source = (render_root / "types.ts").read_text(encoding="utf-8")
        scene_plan_source = (render_root / "scenePlanProps.ts").read_text(encoding="utf-8")
        export_script = (PROJECT_ROOT / "scripts" / "export-mvp-render.mjs").read_text(
            encoding="utf-8"
        )

        self.assertIn("Audio", composition_source)
        self.assertIn("staticFile", composition_source)
        self.assertIn("<Audio", composition_source)
        self.assertIn("audioSrc?: string", types_source)
        self.assertIn("audioSrc", scene_plan_source)
        self.assertIn("data/voice-renders/latest.mp3", export_script)
        self.assertIn("public/mvp/latest.mp3", export_script)
        self.assertIn("sourceAudio", export_script)

    def test_daily_tech_news_short_uses_headline_and_source_card_components(self) -> None:
        render_root = PROJECT_ROOT / "render" / "remotion"

        headline_component = render_root / "HeadlineBlock.tsx"
        source_card_component = render_root / "SourceCard.tsx"
        self.assertTrue(headline_component.is_file())
        self.assertTrue(source_card_component.is_file())

        headline_source = headline_component.read_text(encoding="utf-8")
        source_card_source = source_card_component.read_text(encoding="utf-8")
        composition_source = (render_root / "DailyTechNewsShort.tsx").read_text(encoding="utf-8")
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("type HeadlineBlockProps", headline_source)
        self.assertIn("headline", headline_source)
        self.assertIn("body", headline_source)
        self.assertIn("type SourceCardProps", source_card_source)
        self.assertIn("sourceCard.label", source_card_source)
        self.assertIn("<HeadlineBlock", composition_source)
        self.assertIn("<SourceCard", composition_source)
        self.assertNotIn("scene.sourceCard ?", composition_source)
        self.assertIn("- [x] Tạo component headline/source card", readme)

    def test_source_card_is_not_nested_inside_transformed_headline_block(self) -> None:
        composition_source = (
            PROJECT_ROOT / "render" / "remotion" / "DailyTechNewsShort.tsx"
        ).read_text(encoding="utf-8")

        self.assertIn(
            "</div>\n      <SourceCard sourceCard={scene.sourceCard} />",
            composition_source,
        )

    def test_mvp_render_export_writes_mp4_srt_thumbnail_and_metadata(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        export_script = PROJECT_ROOT / "scripts" / "export-mvp-render.mjs"
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("render:export", package_json["scripts"])
        self.assertEqual(
            "node scripts/export-mvp-render.mjs",
            package_json["scripts"]["render:export"],
        )
        self.assertTrue(export_script.is_file())

        script_source = export_script.read_text(encoding="utf-8")
        self.assertIn("daily-tech-news-short.mp4", script_source)
        self.assertIn("subtitles.srt", script_source)
        self.assertIn("thumbnail.png", script_source)
        self.assertIn("metadata.json", script_source)
        self.assertIn("data/voice-renders/demo.srt", script_source)
        self.assertIn("remotion", script_source)
        self.assertIn("render", script_source)
        self.assertIn("still", script_source)
        self.assertIn("process.execPath", script_source)
        self.assertIn("remotion-cli.js", script_source)
        self.assertNotIn("npx.cmd", script_source)
        self.assertIn("data/scene-plans/latest.json", script_source)
        self.assertIn("--props", script_source)
        self.assertIn("existsSync", script_source)
        self.assertIn("DailyTechNewsShort", script_source)
        self.assertIn("durationSeconds", script_source)
        self.assertIn("- [x] Tạo bước export MP4 + SRT + thumbnail + metadata JSON", readme)


    def test_mvp_render_duration_check_uses_ffprobe_target_range(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        duration_script = PROJECT_ROOT / "scripts" / "check-render-duration.mjs"
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("render:check-duration", package_json["scripts"])
        self.assertEqual(
            "node scripts/check-render-duration.mjs",
            package_json["scripts"]["render:check-duration"],
        )
        self.assertTrue(duration_script.is_file())

        script_source = duration_script.read_text(encoding="utf-8")
        self.assertIn("ffprobe", script_source)
        self.assertIn("@remotion", script_source)
        self.assertIn("result.error", script_source)
        self.assertIn("MIN_DURATION_SECONDS = 60", script_source)
        self.assertIn("MAX_DURATION_SECONDS = 90", script_source)
        self.assertIn("daily-tech-news-short.mp4", script_source)
        self.assertIn("duration", script_source)
        self.assertIn("- [x] Kiểm tra video duration trong ngưỡng mục tiêu", readme)


    def test_mvp_citation_check_passes_when_script_and_scene_are_supported(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))
        citation_script = PROJECT_ROOT / "scripts" / "check-mvp-citations.mjs"
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("qa:check-citations", package_json["scripts"])
        self.assertEqual(
            "node scripts/check-mvp-citations.mjs",
            package_json["scripts"]["qa:check-citations"],
        )
        self.assertTrue(citation_script.is_file())
        self.assertIn("- [x] Kiểm tra claim nào không có citation", readme)

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script.json"
            scene_path = Path(temp_dir) / "scene.json"
            script_path.write_text(
                json.dumps(
                    {
                        "sections": [
                            {
                                "section_id": "section_01",
                                "claims_ref": ["claim_01"],
                                "citations": [
                                    {
                                        "url": "https://example.com/article",
                                        "source_id": "example",
                                        "title": "Example article",
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            scene_path.write_text(
                json.dumps(
                    {
                        "scenes": [
                            {
                                "scene_id": "scene_01",
                                "claims_ref": ["claim_01"],
                                "source_card": {
                                    "label": "Nguồn: Example",
                                    "url": "https://example.com/article",
                                    "source_id": "example",
                                    "title": "Example article",
                                },
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(citation_script),
                    "--script-draft",
                    str(script_path),
                    "--scene-plan",
                    str(scene_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("Citation QA OK", result.stdout)

    def test_mvp_citation_check_fails_for_missing_citations_and_source_cards(self) -> None:
        citation_script = PROJECT_ROOT / "scripts" / "check-mvp-citations.mjs"

        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "script.json"
            scene_path = Path(temp_dir) / "scene.json"
            script_path.write_text(
                json.dumps(
                    {
                        "sections": [
                            {
                                "section_id": "section_missing",
                                "claims_ref": ["claim_01"],
                                "citations": [],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            scene_path.write_text(
                json.dumps(
                    {
                        "scenes": [
                            {
                                "scene_id": "scene_missing",
                                "claims_ref": ["claim_01"],
                                "source_card": None,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(citation_script),
                    "--script-draft",
                    str(script_path),
                    "--scene-plan",
                    str(scene_path),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(1, result.returncode)
        self.assertIn("section_missing", result.stderr)
        self.assertIn("scene_missing", result.stderr)


if __name__ == "__main__":
    unittest.main()
