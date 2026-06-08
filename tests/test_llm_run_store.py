from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from crawling_agent.storage import Repository, connect, initialize_database
from crawling_agent.storage.llm_runs import LLMRunRecord, LLMRunStore


class LLMRunStoreTests(unittest.TestCase):
    def test_records_agent_artifact_under_run_agent_item_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = LLMRunStore(Path(tmp) / "llm-runs")
            record = LLMRunRecord(
                run_id="run-1",
                agent="relevance_filter",
                item_id="article-7",
                model="gpt-test",
                prompt_input={"title": "Speech AI update"},
                raw_response={"output_text": '{"decision":"accept"}'},
                normalized_output={"decision": "accept"},
                validation={"ok": True, "errors": []},
                latency_ms=123,
                usage={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                cost_estimate_usd=0.00001,
            )

            artifact_path = store.record(record)

            self.assertEqual(Path(tmp) / "llm-runs" / "run-1" / "relevance_filter" / "article-7.json", artifact_path)
            artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
            self.assertEqual(1, artifact["schema_version"])
            self.assertEqual("run-1", artifact["run_id"])
            self.assertEqual("relevance_filter", artifact["agent"])
            self.assertEqual("article-7", artifact["item_id"])
            self.assertEqual("gpt-test", artifact["model"])
            self.assertEqual({"title": "Speech AI update"}, artifact["prompt_input"])
            self.assertEqual({"output_text": '{"decision":"accept"}'}, artifact["raw_response"])
            self.assertEqual({"ok": True, "errors": []}, artifact["validation"])
            self.assertEqual(123, artifact["latency_ms"])

    def test_retention_removes_old_artifacts_and_keeps_recent_ones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = LLMRunStore(Path(tmp) / "llm-runs")
            old_path = store.record(
                LLMRunRecord(
                    run_id="old-run",
                    agent="script_writer",
                    item_id="story-1",
                    model="gpt-test",
                    prompt_input={},
                    raw_response={},
                    validation={"ok": True, "errors": []},
                    created_at=datetime.now(UTC) - timedelta(days=20),
                )
            )
            recent_path = store.record(
                LLMRunRecord(
                    run_id="recent-run",
                    agent="scene_planner",
                    item_id="script-1",
                    model="gpt-test",
                    prompt_input={},
                    raw_response={},
                    validation={"ok": True, "errors": []},
                    created_at=datetime.now(UTC),
                )
            )

            removed = store.apply_retention(retention_days=14, now=datetime.now(UTC))

            self.assertIn(old_path, removed)
            self.assertFalse(old_path.exists())
            self.assertTrue(recent_path.exists())

    def test_latest_returns_newest_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = LLMRunStore(Path(tmp) / "llm-runs")
            store.record(
                LLMRunRecord(
                    run_id="run-old",
                    agent="relevance_filter",
                    item_id="article-1",
                    model="gpt-test",
                    prompt_input={},
                    raw_response={},
                    validation={"ok": True, "errors": []},
                    created_at=datetime(2026, 6, 1, tzinfo=UTC),
                )
            )
            newest = store.record(
                LLMRunRecord(
                    run_id="run-new",
                    agent="script_writer",
                    item_id="story-1",
                    model="gpt-test",
                    prompt_input={},
                    raw_response={},
                    validation={"ok": False, "errors": ["bad json"]},
                    created_at=datetime(2026, 6, 2, tzinfo=UTC),
                )
            )

            latest = store.latest()

        self.assertEqual(newest, latest)


class LLMRunRepositoryTests(unittest.TestCase):
    def test_database_records_and_lists_latest_llm_run_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)

                repo.insert_llm_run(
                    run_id="run-old",
                    agent="relevance_filter",
                    item_id="article-1",
                    model="gpt-test",
                    artifact_path="data/llm-runs/run-old/relevance_filter/article-1.json",
                    validation_ok=True,
                    validation_errors=[],
                    latency_ms=10,
                    input_tokens=11,
                    output_tokens=5,
                    total_tokens=16,
                    cost_estimate_usd=0.00001,
                    created_at=datetime(2026, 6, 1, tzinfo=UTC),
                )
                repo.insert_llm_run(
                    run_id="run-new",
                    agent="script_writer",
                    item_id="story-1",
                    model="gpt-test",
                    artifact_path="data/llm-runs/run-new/script_writer/story-1.json",
                    validation_ok=False,
                    validation_errors=["bad json"],
                    created_at=datetime(2026, 6, 2, tzinfo=UTC),
                )

                latest = repo.get_latest_llm_run()

        self.assertIsNotNone(latest)
        assert latest is not None
        self.assertEqual("run-new", latest["run_id"])
        self.assertEqual("script_writer", latest["agent"])
        self.assertEqual(False, latest["validation_ok"])
        self.assertEqual(["bad json"], latest["validation_errors"])

    def test_retention_deletes_old_llm_runs_and_old_rejected_candidate_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.insert_llm_run(
                    run_id="old-run",
                    agent="relevance_filter",
                    item_id="article-1",
                    model="gpt-test",
                    artifact_path="data/llm-runs/old-run/relevance_filter/article-1.json",
                    validation_ok=True,
                    validation_errors=[],
                    created_at=datetime(2026, 5, 1, tzinfo=UTC),
                )
                repo.insert_llm_run(
                    run_id="recent-run",
                    agent="relevance_filter",
                    item_id="article-2",
                    model="gpt-test",
                    artifact_path="data/llm-runs/recent-run/relevance_filter/article-2.json",
                    validation_ok=True,
                    validation_errors=[],
                    created_at=datetime(2026, 6, 5, tzinfo=UTC),
                )
                connection.execute(
                    """
                    INSERT INTO app_logs (timestamp, level, logger, event, message, extra_json)
                    VALUES
                      ('2026-05-01T00:00:00+00:00', 'INFO', 'test', 'relevance_rejected', 'old reject', '{}'),
                      ('2026-06-05T00:00:00+00:00', 'INFO', 'test', 'relevance_rejected', 'recent reject', '{}'),
                      ('2026-05-01T00:00:00+00:00', 'INFO', 'test', 'source_fetch_failed', 'old fetch', '{}')
                    """
                )
                connection.commit()

                removed_runs = repo.delete_llm_runs_older_than(datetime(2026, 5, 25, tzinfo=UTC))
                removed_rejected = repo.delete_app_logs_older_than(
                    datetime(2026, 5, 25, tzinfo=UTC),
                    event="relevance_rejected",
                )
                remaining_run_ids = [
                    row["run_id"]
                    for row in connection.execute("SELECT run_id FROM llm_runs ORDER BY run_id").fetchall()
                ]
                remaining_events = [
                    row["event"]
                    for row in connection.execute("SELECT event FROM app_logs ORDER BY id").fetchall()
                ]

        self.assertEqual(["data/llm-runs/old-run/relevance_filter/article-1.json"], [row["artifact_path"] for row in removed_runs])
        self.assertEqual(1, removed_rejected)
        self.assertEqual(["recent-run"], remaining_run_ids)
        self.assertEqual(["relevance_rejected", "source_fetch_failed"], remaining_events)

    def test_schema_contains_llm_runs_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            connection = sqlite3.connect(db_path)
            try:
                row = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'llm_runs'"
                ).fetchone()
            finally:
                connection.close()

        self.assertIsNotNone(row)


if __name__ == "__main__":
    unittest.main()
