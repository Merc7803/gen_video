import argparse

from crawling_agent.config import Settings
from crawling_agent.ingestion.crawl_window import INITIAL_CRAWL_WINDOW_DAYS
from crawling_agent.observability import configure_logging
from crawling_agent.worker import CrawlRunner


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return parsed


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the crawling agent worker.")
    parser.add_argument("--once", action="store_true", help="Run one crawl cycle and exit.")
    parser.add_argument("--no-progress", action="store_true", help="Disable human-readable progress output.")
    parser.add_argument("--backfill", action="store_true", help="Run a manual backfill without advancing source cursors.")
    parser.add_argument("--source", help="Source id to backfill.")
    parser.add_argument("--days", type=positive_int, default=INITIAL_CRAWL_WINDOW_DAYS, help="Backfill lookback window in days.")
    args = parser.parse_args()

    if args.backfill:
        if not args.once:
            parser.error("--backfill requires --once")
        if not args.source:
            parser.error("--backfill requires --source")

    settings = Settings.from_env()
    configure_logging(settings.log_level)
    runner = CrawlRunner(
        settings,
        show_progress=not args.no_progress,
        source_filter=args.source if args.backfill else None,
        crawl_window_days=args.days,
        use_source_cursor=not args.backfill,
        commit_source_cursor=not args.backfill,
    )
    if args.once:
        result = runner.run_once()
        if result.status == "failed":
            raise SystemExit(1)
        return
    runner.run_forever()


if __name__ == "__main__":
    main()
