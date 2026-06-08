from __future__ import annotations

import argparse
import json
from pathlib import Path

from crawling_agent.storage import Repository, connect, initialize_database


def _int_or_none(value: object) -> int | None:
    return int(value) if isinstance(value, int | float) else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Record an LLM run artifact in the SQLite manifest.")
    parser.add_argument("--database", default="data/crawling_agent.sqlite3")
    parser.add_argument("--artifact", required=True)
    args = parser.parse_args()

    db_path = Path(args.database)
    artifact_path = Path(args.artifact)
    initialize_database(db_path)
    artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
    validation = artifact.get("validation") or {}
    usage = artifact.get("usage") or {}

    with connect(db_path) as connection:
        Repository(connection).insert_llm_run(
            run_id=str(artifact["run_id"]),
            agent=str(artifact["agent"]),
            item_id=str(artifact["item_id"]),
            model=str(artifact["model"]),
            artifact_path=str(artifact_path),
            validation_ok=validation.get("ok") is True,
            validation_errors=list(validation.get("errors") or []),
            latency_ms=_int_or_none(artifact.get("latency_ms")),
            input_tokens=_int_or_none(usage.get("input_tokens")),
            output_tokens=_int_or_none(usage.get("output_tokens")),
            total_tokens=_int_or_none(usage.get("total_tokens")),
            cost_estimate_usd=artifact.get("cost_estimate_usd"),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
