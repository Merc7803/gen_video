import argparse

from crawling_agent.config import Settings
from crawling_agent.observability import configure_logging
from crawling_agent.worker import CrawlRunner


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the crawling agent worker.")
    parser.add_argument("--once", action="store_true", help="Run one crawl cycle and exit.")
    parser.add_argument("--no-progress", action="store_true", help="Disable human-readable progress output.")
    args = parser.parse_args()

    settings = Settings.from_env()
    configure_logging(settings.log_level)
    runner = CrawlRunner(settings, show_progress=not args.no_progress)
    if args.once:
        result = runner.run_once()
        if result.status == "failed":
            raise SystemExit(1)
        return
    runner.run_forever()


if __name__ == "__main__":
    main()
