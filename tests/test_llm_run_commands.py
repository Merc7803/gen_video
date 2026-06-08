from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from crawling_agent.storage import Repository, connect, initialize_database


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class LLMRunCommandTests(unittest.TestCase):
    def test_package_scripts_include_latest_and_retention_commands(self) -> None:
        package_json = json.loads((PROJECT_ROOT / "package.json").read_text(encoding="utf-8"))

        self.assertEqual("node scripts/show-latest-llm-run.mjs", package_json["scripts"]["llm:latest"])
        self.assertEqual("node scripts/apply-retention-policy.mjs", package_json["scripts"]["storage:retention"])

    def test_latest_command_prints_newest_llm_artifact_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "llm-runs"
            old_path = root / "run-old" / "relevance_filter" / "article-1.json"
            new_path = root / "run-new" / "script_writer" / "story-1.json"
            old_path.parent.mkdir(parents=True)
            new_path.parent.mkdir(parents=True)
            old_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "created_at": "2026-06-01T00:00:00+00:00",
                        "run_id": "run-old",
                        "agent": "relevance_filter",
                        "item_id": "article-1",
                        "model": "gpt-test",
                        "validation": {"ok": True, "errors": []},
                    }
                ),
                encoding="utf-8",
            )
            new_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "created_at": "2026-06-02T00:00:00+00:00",
                        "run_id": "run-new",
                        "agent": "script_writer",
                        "item_id": "story-1",
                        "model": "gpt-test",
                        "validation": {"ok": False, "errors": ["bad json"]},
                    }
                ),
                encoding="utf-8",
            )

            result = subprocess.run(
                ["node", "scripts/show-latest-llm-run.mjs", "--root", str(root)],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("run-new", result.stdout)
        self.assertIn("script_writer", result.stdout)
        self.assertIn("story-1", result.stdout)
        self.assertIn("bad json", result.stdout)

    def test_latest_command_can_read_latest_run_from_database_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.insert_llm_run(
                    run_id="run-db",
                    agent="scene_planner",
                    item_id="script-1",
                    model="gpt-test",
                    artifact_path="data/llm-runs/run-db/scene_planner/script-1.json",
                    validation_ok=False,
                    validation_errors=["scene validation failed"],
                    created_at=datetime(2026, 6, 3, tzinfo=UTC),
                )

            result = subprocess.run(
                ["node", "scripts/show-latest-llm-run.mjs", "--database", str(db_path)],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("run-db", result.stdout)
        self.assertIn("scene_planner", result.stdout)
        self.assertIn("validation_ok: false", result.stdout)
        self.assertIn("scene validation failed", result.stdout)

    def test_retention_command_removes_old_llm_and_raw_payload_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            llm_root = Path(temp_dir) / "llm-runs"
            raw_root = Path(temp_dir) / "raw-payloads"
            old_llm = llm_root / "run-old" / "relevance_filter" / "article-1.json"
            recent_llm = llm_root / "run-new" / "relevance_filter" / "article-2.json"
            old_raw = raw_root / "old-run" / "src" / "feed" / "old.xml"
            recent_raw = raw_root / "new-run" / "src" / "feed" / "new.xml"
            now = datetime.now(UTC)
            for file_path in [old_llm, recent_llm, old_raw, recent_raw]:
                file_path.parent.mkdir(parents=True, exist_ok=True)
                file_path.write_text("{}", encoding="utf-8")
            old_llm.write_text(
                json.dumps({"created_at": (now - timedelta(days=40)).isoformat()}),
                encoding="utf-8",
            )
            recent_llm.write_text(
                json.dumps({"created_at": now.isoformat()}),
                encoding="utf-8",
            )

            old_timestamp = (now - timedelta(days=40)).timestamp()
            recent_timestamp = now.timestamp()
            for file_path in [old_llm, old_raw]:
                file_path.touch()
                file_path.chmod(0o666)
                import os

                os.utime(file_path, (old_timestamp, old_timestamp))
            for file_path in [recent_llm, recent_raw]:
                import os

                os.utime(file_path, (recent_timestamp, recent_timestamp))

            result = subprocess.run(
                [
                    "node",
                    "scripts/apply-retention-policy.mjs",
                    "--llm-run-root",
                    str(llm_root),
                    "--raw-payload-root",
                    str(raw_root),
                    "--llm-days",
                    "14",
                    "--raw-days",
                    "30",
                    "--now",
                    now.isoformat(),
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            self.assertFalse(old_llm.exists())
            self.assertTrue(recent_llm.exists())
            self.assertFalse(old_raw.exists())
            self.assertTrue(recent_raw.exists())

    def test_retention_command_deletes_database_llm_runs_and_rejected_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "test.sqlite3"
            llm_root = Path(temp_dir) / "llm-runs"
            old_artifact = llm_root / "old-run" / "relevance_filter" / "article-1.json"
            recent_artifact = llm_root / "recent-run" / "relevance_filter" / "article-2.json"
            old_artifact.parent.mkdir(parents=True)
            recent_artifact.parent.mkdir(parents=True)
            old_artifact.write_text("{}", encoding="utf-8")
            recent_artifact.write_text("{}", encoding="utf-8")

            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.insert_llm_run(
                    run_id="old-run",
                    agent="relevance_filter",
                    item_id="article-1",
                    model="gpt-test",
                    artifact_path=str(old_artifact),
                    validation_ok=True,
                    validation_errors=[],
                    created_at=datetime(2026, 5, 1, tzinfo=UTC),
                )
                repo.insert_llm_run(
                    run_id="recent-run",
                    agent="relevance_filter",
                    item_id="article-2",
                    model="gpt-test",
                    artifact_path=str(recent_artifact),
                    validation_ok=True,
                    validation_errors=[],
                    created_at=datetime(2026, 6, 5, tzinfo=UTC),
                )
                connection.execute(
                    """
                    INSERT INTO app_logs (timestamp, level, logger, event, message, extra_json)
                    VALUES
                      ('2026-05-01T00:00:00+00:00', 'INFO', 'test', 'relevance_rejected', 'old reject', '{}'),
                      ('2026-06-05T00:00:00+00:00', 'INFO', 'test', 'relevance_rejected', 'recent reject', '{}')
                    """
                )
                connection.commit()

            result = subprocess.run(
                [
                    "node",
                    "scripts/apply-retention-policy.mjs",
                    "--database",
                    str(db_path),
                    "--llm-days",
                    "14",
                    "--rejected-days",
                    "14",
                    "--now",
                    "2026-06-08T00:00:00+00:00",
                ],
                cwd=PROJECT_ROOT,
                check=False,
                capture_output=True,
                text=True,
            )

            with connect(db_path) as connection:
                remaining_runs = [
                    row["run_id"] for row in connection.execute("SELECT run_id FROM llm_runs ORDER BY run_id").fetchall()
                ]
                remaining_rejected = connection.execute(
                    "SELECT COUNT(*) FROM app_logs WHERE event = 'relevance_rejected'"
                ).fetchone()[0]

            self.assertEqual(0, result.returncode, result.stderr)
            self.assertFalse(old_artifact.exists())
            self.assertTrue(recent_artifact.exists())
            self.assertEqual(["recent-run"], remaining_runs)
            self.assertEqual(1, remaining_rejected)
