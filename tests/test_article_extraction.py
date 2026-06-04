import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from crawling_agent.domain import ArticleCandidate, Source, utc_now
from crawling_agent.extraction import canonicalize_url, content_hash
from crawling_agent.extraction.article import ArticleExtractionService
from crawling_agent.ingestion.fetch import WebFetchResponse
from crawling_agent.storage import LocalObjectStore, Repository, connect, initialize_database


class FakeFetcher:
    def __init__(self, body: bytes) -> None:
        self.body = body
        self.urls: list[str] = []

    def fetch(self, url: str) -> WebFetchResponse:
        self.urls.append(url)
        return WebFetchResponse(status=200, body=self.body, url=url)


class ArticleExtractionTests(unittest.TestCase):
    def test_extracts_pending_article_text_and_records_raw_html_payload(self) -> None:
        html = b"""
        <html>
          <head>
            <title>Speech AI Launch</title>
            <meta name="description" content="A new speech model ships.">
          </head>
          <body>
            <article>
              <h1>Speech AI Launch</h1>
              <p>OpenAI released a new speech model for real-time voice apps.</p>
              <p>The release focuses on lower latency and more natural conversation.</p>
            </article>
          </body>
        </html>
        """

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            initialize_database(db_path)
            with connect(db_path) as connection:
                repo = Repository(connection)
                repo.upsert_sources([Source(id="openai-news", name="OpenAI News", type="rss")])
                repo.create_run("extract-run", 1)
                repo.insert_article(
                    ArticleCandidate(
                        title="Speech AI Launch",
                        url="https://example.com/speech-ai",
                        canonical_url=canonicalize_url("https://example.com/speech-ai"),
                        content_hash=content_hash("Speech AI Launch", None, "openai-news"),
                        source_id="openai-news",
                        discovered_at=utc_now(),
                        summary="Feed summary",
                        raw_metadata={"adapter": "rss"},
                    )
                )

                service = ArticleExtractionService(
                    repository=repo,
                    object_store=LocalObjectStore(Path(tmp) / "raw-payloads"),
                    fetcher=FakeFetcher(html),
                    run_id="extract-run",
                )

                result = service.extract_pending(limit=5)

                article = repo.list_articles(limit=1)[0]
                payloads = repo.list_raw_payloads("extract-run")
                self.assertEqual(result.selected_count, 1)
                self.assertEqual(result.extracted_count, 1)
                self.assertIn("real-time voice apps", article["content_text"])
                self.assertEqual(article["raw_metadata"]["adapter"], "rss")
                self.assertEqual(article["raw_metadata"]["extraction"]["engine"], "trafilatura")
                self.assertEqual(article["raw_metadata"]["extraction"]["status"], "success")
                self.assertEqual(payloads[0]["payload_type"], "article_html")
                self.assertEqual(payloads[0]["content_type"], "text/html")

    def test_extraction_cli_passes_limit_to_service(self) -> None:
        from crawling_agent.extraction.__main__ import main

        result = Mock(selected_count=7, extracted_count=7, failed_count=0)
        service = Mock()
        service.extract_pending.return_value = result

        with (
            patch("crawling_agent.extraction.__main__.Settings") as settings_cls,
            patch("crawling_agent.extraction.__main__.initialize_database"),
            patch("crawling_agent.extraction.__main__.connect") as connect,
            patch("crawling_agent.extraction.__main__.Repository"),
            patch("crawling_agent.extraction.__main__.LocalObjectStore"),
            patch("crawling_agent.extraction.__main__.WebFetcher"),
            patch("crawling_agent.extraction.__main__.ArticleExtractionService", return_value=service),
        ):
            settings_cls.from_env.return_value.database_path = "db.sqlite3"
            connection = connect.return_value.__enter__.return_value
            with contextlib.redirect_stdout(io.StringIO()):
                exit_code = main(["--limit", "7"])

        self.assertEqual(exit_code, 0)
        self.assertIsNotNone(connection)
        service.extract_pending.assert_called_once_with(limit=7)

    def test_extraction_cli_creates_and_finishes_crawl_run(self) -> None:
        from crawling_agent.extraction.__main__ import main

        result = Mock(selected_count=3, extracted_count=2, failed_count=1)
        service = Mock()
        service.extract_pending.return_value = result

        with (
            patch("crawling_agent.extraction.__main__.Settings") as settings_cls,
            patch("crawling_agent.extraction.__main__.initialize_database"),
            patch("crawling_agent.extraction.__main__.connect"),
            patch("crawling_agent.extraction.__main__.Repository") as repository_cls,
            patch("crawling_agent.extraction.__main__.LocalObjectStore"),
            patch("crawling_agent.extraction.__main__.WebFetcher"),
            patch("crawling_agent.extraction.__main__.ArticleExtractionService", return_value=service) as service_cls,
            patch("crawling_agent.extraction.__main__.uuid4", return_value="extract-run-1"),
        ):
            settings_cls.from_env.return_value.database_path = "db.sqlite3"
            repo = repository_cls.return_value
            with contextlib.redirect_stdout(io.StringIO()):
                exit_code = main(["--limit", "3"])

        self.assertEqual(exit_code, 1)
        repo.create_run.assert_called_once_with("extract-run-1", 0)
        service_cls.assert_called_once()
        self.assertEqual(service_cls.call_args.kwargs["run_id"], "extract-run-1")
        repo.finish_run.assert_called_once_with("extract-run-1", "partial_success", 3, 2, 0, 1)

    def test_extraction_cli_rejects_negative_limit(self) -> None:
        from crawling_agent.extraction.__main__ import main

        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:
                main(["--limit", "-1"])

        self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
