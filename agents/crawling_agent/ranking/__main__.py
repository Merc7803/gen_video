from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from uuid import uuid4

import httpx

from crawling_agent.config import Settings
from crawling_agent.ranking.story import (
    DEFAULT_RANKING_MODEL,
    LLMRankingConfigurationError,
    LLMRankingResponseError,
    OpenAIRankingClient,
    rank_articles,
    rank_articles_with_llm,
    write_ranked_preview,
    write_ranked_stories,
)
from crawling_agent.storage import Repository, connect, initialize_database
from crawling_agent.storage.llm_runs import LLMRunStore


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rank extracted stories for the MVP demo.")
    parser.add_argument("--limit", type=_positive_int, default=50, help="Maximum articles to consider.")
    parser.add_argument("--top", type=_positive_int, default=3, help="Number of ranked stories to keep.")
    parser.add_argument(
        "--strategy",
        choices=("baseline", "llm"),
        default="baseline",
        help="Ranking strategy. Use llm for MVP v3 LLM-first ranking.",
    )
    parser.add_argument(
        "--candidate-limit",
        type=_positive_int,
        default=20,
        help="Maximum relevance-passed candidates to send to LLM ranking.",
    )
    parser.add_argument(
        "--output",
        default="data/ranked-stories/latest.json",
        help="Path to write ranked story JSON.",
    )
    parser.add_argument(
        "--preview-output",
        default=None,
        help="Optional path to write a Markdown preview for manual ranking review.",
    )
    parser.add_argument(
        "--llm-run-root",
        default="data/llm-runs",
        help="Root path for raw LLM ranking artifacts.",
    )
    parser.add_argument(
        "--llm-timeout-seconds",
        type=_positive_float,
        default=float(os.getenv("RANKING_TIMEOUT_SECONDS", "90")),
        help="OpenAI request timeout for LLM ranking.",
    )
    parser.add_argument(
        "--llm-max-attempts",
        type=_positive_int,
        default=int(os.getenv("RANKING_MAX_ATTEMPTS", "2")),
        help="Maximum OpenAI attempts for LLM ranking.",
    )
    args = parser.parse_args(argv)

    _progress(0, "Loading settings and database")
    settings = Settings.from_env()
    initialize_database(settings.database_path)
    with connect(settings.database_path) as connection:
        repository = Repository(connection)
        articles = repository.list_articles(limit=args.limit)
        sources_by_id = {str(source["id"]): source for source in repository.list_sources()}
    _progress(25, f"Loaded {len(articles)} articles and {len(sources_by_id)} sources")

    if args.strategy == "llm":
        try:
            _progress(40, f"Preparing up to {args.candidate_limit} relevance-passed candidates")
            client = OpenAIRankingClient(
                api_key=settings.openai_api_key or "",
                timeout_seconds=args.llm_timeout_seconds,
                max_attempts=args.llm_max_attempts,
                progress_callback=lambda message: _progress(60, message),
            )
            _progress(50, "Calling LLM Ranking Agent")
            ranked = rank_articles_with_llm(
                articles,
                sources_by_id,
                client=client,
                model=os.getenv("RANKING_MODEL", DEFAULT_RANKING_MODEL),
                top=args.top,
                candidate_limit=args.candidate_limit,
                run_id=str(uuid4()),
                audit_store=LLMRunStore(args.llm_run_root),
            )
            _progress(75, "Validated LLM ranking output")
        except httpx.TimeoutException:
            print(
                "LLM ranking timed out. Try lowering --candidate-limit or increasing "
                "--llm-timeout-seconds / RANKING_TIMEOUT_SECONDS.",
                file=sys.stderr,
            )
            return 1
        except (LLMRankingConfigurationError, LLMRankingResponseError, httpx.HTTPError) as exc:
            print(f"LLM ranking failed: {exc}", file=sys.stderr)
            return 1
    else:
        _progress(50, "Running baseline ranking")
        ranked = rank_articles(articles, sources_by_id, top=args.top)
        _progress(75, "Validated baseline ranking output")
    _progress(85, "Writing ranked story outputs")
    write_ranked_stories(ranked, Path(args.output))
    if args.preview_output:
        write_ranked_preview(ranked, Path(args.preview_output))
    _progress(
        100,
        "Ranked stories written: "
        f"output={args.output}, count={len(ranked)}, filtered_out={ranked.filtered_out_count}",
    )
    return 0


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return parsed


def _positive_float(value: str) -> float:
    parsed = float(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return parsed


def _progress(percent: int, message: str) -> None:
    print(f"[rank] {percent}% {message}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
