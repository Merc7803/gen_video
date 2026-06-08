from __future__ import annotations

import argparse
from pathlib import Path

from crawling_agent.storage import Repository, connect


def main() -> int:
    parser = argparse.ArgumentParser(description="Show latest LLM run from SQLite manifest.")
    parser.add_argument("--database", default="data/crawling_agent.sqlite3")
    args = parser.parse_args()

    db_path = Path(args.database)
    with connect(db_path) as connection:
        latest = Repository(connection).get_latest_llm_run()

    if latest is None:
        print(f"No LLM run manifest found in {db_path}")
        return 0

    print(f"path: {latest['artifact_path']}")
    print(f"run_id: {latest['run_id']}")
    print(f"agent: {latest['agent']}")
    print(f"item_id: {latest['item_id']}")
    print(f"model: {latest['model']}")
    print(f"created_at: {latest['created_at']}")
    print(f"latency_ms: {latest.get('latency_ms') or 'unknown'}")
    print(f"validation_ok: {str(bool(latest['validation_ok'])).lower()}")
    errors = latest.get("validation_errors") or []
    if errors:
        print(f"validation_errors: {'; '.join(errors)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
