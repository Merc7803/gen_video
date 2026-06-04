from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from crawling_agent.config import Settings
from crawling_agent.ranking.story import rank_articles, write_ranked_stories
from crawling_agent.storage import Repository, connect, initialize_database


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rank extracted stories for the MVP demo.")
    parser.add_argument("--limit", type=_positive_int, default=50, help="Maximum articles to consider.")
    parser.add_argument("--top", type=_positive_int, default=3, help="Number of ranked stories to keep.")
    parser.add_argument(
        "--output",
        default="data/ranked-stories/latest.json",
        help="Path to write ranked story JSON.",
    )
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    initialize_database(settings.database_path)
    with connect(settings.database_path) as connection:
        repository = Repository(connection)
        articles = repository.list_articles(limit=args.limit)
        sources_by_id = {str(source["id"]): source for source in repository.list_sources()}

    ranked = rank_articles(articles, sources_by_id, top=args.top)
    write_ranked_stories(ranked, Path(args.output))
    print(
        "Ranked stories written: "
        f"output={args.output}, count={len(ranked)}, filtered_out={ranked.filtered_out_count}"
    )
    return 0


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return parsed


if __name__ == "__main__":
    raise SystemExit(main())
