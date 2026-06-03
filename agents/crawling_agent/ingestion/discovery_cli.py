from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from crawling_agent.config import load_sources
from crawling_agent.ingestion.discovery import DiscoveryAdapter, DiscoveryReport, write_discovery_report


DEFAULT_SOURCES_PATH = Path("config/sources.yaml")
DEFAULT_OUTPUT_PATH = Path("data/discovery-reports/latest.json")


def run_discovery(
    sources_path: str | Path = DEFAULT_SOURCES_PATH,
    output_path: str | Path = DEFAULT_OUTPUT_PATH,
) -> int:
    sources = load_sources(sources_path)
    adapter = DiscoveryAdapter()
    reports: list[DiscoveryReport] = []

    for source in sources:
        if not source.enabled or source.type != "rss" or not source.url:
            continue
        reports.append(adapter.discover(source))

    write_discovery_report(reports, output_path)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write sitemap/feed discovery report JSON.")
    parser.add_argument("--sources", default=str(DEFAULT_SOURCES_PATH), help="Path to sources config.")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_PATH), help="Path to output JSON report.")
    args = parser.parse_args(argv)
    return run_discovery(args.sources, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
