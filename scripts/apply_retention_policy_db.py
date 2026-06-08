from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path

from crawling_agent.storage import Repository, connect


def _parse_now(value: str | None) -> datetime:
    if not value:
        return datetime.now(UTC)
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply database-backed debug retention policy.")
    parser.add_argument("--database", default="data/crawling_agent.sqlite3")
    parser.add_argument("--llm-days", type=int, default=14)
    parser.add_argument("--rejected-days", type=int, default=14)
    parser.add_argument("--now")
    args = parser.parse_args()

    now = _parse_now(args.now)
    db_path = Path(args.database)
    with connect(db_path) as connection:
        repo = Repository(connection)
        removed_runs = repo.delete_llm_runs_older_than(now - timedelta(days=max(0, args.llm_days)))
        removed_rejected = repo.delete_app_logs_older_than(
            now - timedelta(days=max(0, args.rejected_days)),
            event="relevance_rejected",
        )

    removed_artifacts = 0
    for run in removed_runs:
        artifact_path = Path(run["artifact_path"])
        if artifact_path.exists():
            artifact_path.unlink()
            removed_artifacts += 1

    print(f"Removed {len(removed_runs)} LLM run manifest row(s) older than {args.llm_days} day(s).")
    print(f"Removed {removed_artifacts} LLM artifact file(s).")
    print(f"Removed {removed_rejected} rejected candidate log row(s) older than {args.rejected_days} day(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
