from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class MvpFixtureArtifactTests(unittest.TestCase):
    def test_package_declares_fixture_bootstrap_command(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))

        self.assertEqual(
            "node scripts/bootstrap-mvp-fixtures.mjs",
            package_json["scripts"]["mvp:bootstrap-fixtures"],
        )

    def test_demo_fixtures_are_committable_snapshots(self) -> None:
        fixture_root = PROJECT_ROOT / "fixtures" / "mvp"
        script_fixture = fixture_root / "script-draft.json"
        scene_fixture = fixture_root / "scene-plan.json"

        self.assertTrue(script_fixture.is_file())
        self.assertTrue(scene_fixture.is_file())

        script_draft = json.loads(script_fixture.read_text(encoding="utf-8"))
        scene_plan = json.loads(scene_fixture.read_text(encoding="utf-8"))

        self.assertEqual("script_mvp_latest", script_draft["script_id"])
        self.assertEqual("scene_plan_mvp_latest", scene_plan["scene_plan_id"])
        self.assertGreaterEqual(len(script_draft["sections"]), 1)
        self.assertGreaterEqual(len(scene_plan["scenes"]), 1)

    def test_bootstrap_script_copies_fixtures_to_runtime_latest_paths(self) -> None:
        bootstrap_script = PROJECT_ROOT / "scripts" / "bootstrap-mvp-fixtures.mjs"
        self.assertTrue(bootstrap_script.is_file())

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            script_fixture = temp_root / "fixtures" / "script-draft.json"
            scene_fixture = temp_root / "fixtures" / "scene-plan.json"
            script_output = temp_root / "data" / "script-drafts" / "latest.json"
            scene_output = temp_root / "data" / "scene-plans" / "latest.json"
            script_fixture.parent.mkdir(parents=True)
            scene_fixture.parent.mkdir(parents=True, exist_ok=True)

            script_fixture.write_text(
                json.dumps({"script_id": "script_test"}, ensure_ascii=False),
                encoding="utf-8",
            )
            scene_fixture.write_text(
                json.dumps({"scene_plan_id": "scene_test"}, ensure_ascii=False),
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "node",
                    str(bootstrap_script),
                    "--script-fixture",
                    str(script_fixture),
                    "--scene-fixture",
                    str(scene_fixture),
                    "--script-output",
                    str(script_output),
                    "--scene-output",
                    str(scene_output),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(
                {"script_id": "script_test"},
                json.loads(script_output.read_text(encoding="utf-8")),
            )
            self.assertEqual(
                {"scene_plan_id": "scene_test"},
                json.loads(scene_output.read_text(encoding="utf-8")),
            )
            self.assertIn("Bootstrapped MVP fixtures", result.stdout)


if __name__ == "__main__":
    unittest.main()
