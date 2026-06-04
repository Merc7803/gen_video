from __future__ import annotations

import argparse
from collections.abc import Sequence
from uuid import uuid4

from crawling_agent.config import Settings
from crawling_agent.extraction.article import ArticleExtractionService
from crawling_agent.ingestion.fetch import FetchPolicy, WebFetcher
from crawling_agent.storage import LocalObjectStore, Repository, connect, initialize_database


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract article text and metadata with Trafilatura.")
    parser.add_argument("--limit", type=_non_negative_int, default=20, help="Maximum pending articles to extract.")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    initialize_database(settings.database_path)
    run_id = str(uuid4())
    fetcher = WebFetcher(
        FetchPolicy(
            timeout_seconds=settings.http_timeout_seconds,
            user_agent=settings.http_user_agent,
            retries=1,
            backoff_seconds=1,
        )
    )
    with connect(settings.database_path) as connection:
        repository = Repository(connection)
        repository.create_run(run_id, 0)
        service = ArticleExtractionService(
            repository=repository,
            object_store=LocalObjectStore(settings.raw_payload_store_path),
            fetcher=fetcher,
            run_id=run_id,
        )
        result = service.extract_pending(limit=args.limit)
        repository.finish_run(
            run_id,
            _status_for(result.selected_count, result.extracted_count, result.failed_count),
            result.selected_count,
            result.extracted_count,
            0,
            result.failed_count,
        )

    print(
        "Article extraction finished: "
        f"selected={result.selected_count}, extracted={result.extracted_count}, failed={result.failed_count}"
    )
    return 0 if result.failed_count == 0 else 1


def _non_negative_int(value: str) -> int:
    parsed = int(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be greater than or equal to 0")
    return parsed


def _status_for(selected_count: int, extracted_count: int, failed_count: int) -> str:
    if failed_count == 0:
        return "success"
    if selected_count > 0 and extracted_count == 0:
        return "failed"
    return "partial_success"


if __name__ == "__main__":
    raise SystemExit(main())
