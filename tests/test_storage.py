import tempfile
import unittest
from pathlib import Path

from crawling_agent.domain import ArticleCandidate, CrawlStep, Source, utc_now
from crawling_agent.extraction import canonicalize_url, content_hash
from crawling_agent.storage import Repository, connect, initialize_database


class StorageTests(unittest.TestCase):
    def test_insert_duplicate_and_run_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([Source(id="src", name="Source", type="rss", url="https://example.com/feed")])
                repo.create_run("run1", 1)
                repo.record_step(CrawlStep(run_id="run1", source_id="src", step="fetch", status="success", output_count=1))
                article = ArticleCandidate(
                    title="Title",
                    url="https://example.com/a",
                    canonical_url=canonicalize_url("https://example.com/a"),
                    content_hash=content_hash("Title", None, "src"),
                    source_id="src",
                    discovered_at=utc_now(),
                )
                first, _ = repo.insert_article(article)
                second, _ = repo.insert_article(article)
                repo.finish_run("run1", "success", 1, 1, 1, 0)
                self.assertTrue(first)
                self.assertFalse(second)
                self.assertEqual(len(repo.list_articles()), 1)
                self.assertEqual(len(repo.list_run_steps("run1")), 1)


if __name__ == "__main__":
    unittest.main()
