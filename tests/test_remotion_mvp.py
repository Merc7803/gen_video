from __future__ import annotations

import json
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

    def test_daily_tech_news_short_uses_default_props_skeleton(self) -> None:
        render_root = PROJECT_ROOT / "render" / "remotion"

        default_scenes_source = (render_root / "defaultScenes.ts").read_text(encoding="utf-8")
        root_source = (render_root / "Root.tsx").read_text(encoding="utf-8")
        composition_source = (render_root / "DailyTechNewsShort.tsx").read_text(encoding="utf-8")

        self.assertIn("DEFAULT_DAILY_TECH_NEWS_SHORT_PROPS", default_scenes_source)
        self.assertIn("DAILY_TECH_NEWS_SHORT_DURATION_IN_FRAMES", default_scenes_source)
        self.assertIn("defaultProps={DEFAULT_DAILY_TECH_NEWS_SHORT_PROPS}", root_source)
        self.assertIn(
            "durationInFrames={DAILY_TECH_NEWS_SHORT_DURATION_IN_FRAMES}",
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


if __name__ == "__main__":
    unittest.main()
