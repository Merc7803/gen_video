from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from crawling_agent.domain import ArticleCandidate, Source
from crawling_agent.extraction import canonicalize_url, content_hash
from crawling_agent.ingestion.crawl_window import apply_crawl_window, commit_crawl_window_cursor
from crawling_agent.storage import Repository, connect, initialize_database


NOW = datetime(2026, 6, 5, 8, 0, tzinfo=timezone.utc)


def candidate(title: str, published_at: datetime | None, discovered_at: datetime) -> ArticleCandidate:
    return ArticleCandidate(
        title=title,
        url=f"https://example.com/{title.lower().replace(' ', '-')}",
        canonical_url=canonicalize_url(f"https://example.com/{title.lower().replace(' ', '-')}"),
        content_hash=content_hash(title, published_at, "src"),
        source_id="src",
        published_at=published_at,
        discovered_at=discovered_at,
    )


class CrawlWindowTests(unittest.TestCase):
    def test_first_crawl_keeps_only_candidates_from_last_thirty_days(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")
                repo.upsert_sources([source])
                recent = candidate("Recent speech AI", NOW - timedelta(days=2), NOW)
                within_month = candidate("Monthly speech AI", NOW - timedelta(days=10), NOW - timedelta(days=10))
                old = candidate("Old speech AI", NOW - timedelta(days=31), NOW - timedelta(days=31))

                result = apply_crawl_window(repo, source, [recent, within_month, old], now=NOW)

                self.assertEqual([recent, within_month], result.candidates)
                self.assertEqual(1, result.skipped_initial_window)
                self.assertEqual(0, result.skipped_before_cursor)
                self.assertIsNone(repo.get_source_cursor("src"))

                commit_crawl_window_cursor(repo, source, result, now=NOW)

                cursor = repo.get_source_cursor("src")
                self.assertIsNotNone(cursor)
                self.assertEqual(recent.published_at.isoformat(), cursor["last_seen_published_at"])

    def test_next_crawl_keeps_only_candidates_newer_than_source_cursor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")
                repo.upsert_sources([source])
                repo.update_source_cursor(
                    "src",
                    last_successful_scan_at=NOW - timedelta(hours=1),
                    last_seen_published_at=NOW - timedelta(hours=2),
                )
                fresh = candidate("Fresh speech AI", NOW - timedelta(minutes=30), NOW)
                stale = candidate("Stale speech AI", NOW - timedelta(hours=3), NOW)

                result = apply_crawl_window(repo, source, [fresh, stale], now=NOW)

                self.assertEqual([fresh], result.candidates)
                self.assertEqual(0, result.skipped_initial_window)
                self.assertEqual(1, result.skipped_before_cursor)

                commit_crawl_window_cursor(repo, source, result, now=NOW)

                cursor = repo.get_source_cursor("src")
                self.assertEqual(fresh.published_at.isoformat(), cursor["last_seen_published_at"])

    def test_candidate_without_published_at_uses_discovered_at(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")
                repo.upsert_sources([source])
                recent_without_publish_date = candidate("Recent discovered speech AI", None, NOW)

                result = apply_crawl_window(repo, source, [recent_without_publish_date], now=NOW)

                self.assertEqual([recent_without_publish_date], result.candidates)
                self.assertIsNone(repo.get_source_cursor("src"))

                commit_crawl_window_cursor(repo, source, result, now=NOW)

                cursor = repo.get_source_cursor("src")
                self.assertEqual(
                    recent_without_publish_date.discovered_at.isoformat(),
                    cursor["last_seen_published_at"],
                )

    def test_cursor_is_not_advanced_when_filtered_candidates_are_not_committed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                source = Source(id="src", name="Source", type="rss", url="https://example.com/feed")
                repo.upsert_sources([source])
                recent = candidate("Recent speech AI", NOW - timedelta(days=1), NOW)

                result = apply_crawl_window(repo, source, [recent], now=NOW)

                self.assertEqual([recent], result.candidates)
                self.assertIsNone(repo.get_source_cursor("src"))


if __name__ == "__main__":
    unittest.main()
