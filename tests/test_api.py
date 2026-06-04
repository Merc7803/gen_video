import unittest

from fastapi.testclient import TestClient

from crawling_agent.api.app import create_app, get_repository


class FakeRepository:
    article = {
        "id": 123,
        "title": "Speech AI Launch",
        "url": "https://example.com/speech-ai",
        "source_id": "openai-news",
        "source_name": "OpenAI News",
        "published_at": "2026-06-04T00:00:00+00:00",
        "discovered_at": "2026-06-04T00:00:00+00:00",
        "language": "en",
        "summary": "Summary",
        "content_text": "Extracted content",
        "raw_metadata": {},
    }

    def list_articles(self, *args, **kwargs):
        return [self.article]

    def list_sources(self):
        return []

    def get_article(self, article_id):
        if article_id == self.article["id"]:
            return self.article
        return None


class ApiTests(unittest.TestCase):
    def test_articles_page_renders(self):
        client = TestClient(create_app())
        response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Crawling Agent", response.text)

    def test_api_runs_returns_items(self):
        client = TestClient(create_app())
        response = client.get("/api/runs")
        self.assertEqual(response.status_code, 200)
        self.assertIn("items", response.json())

    def test_articles_page_links_to_detail_page(self):
        app = create_app()

        def override_repository():
            yield FakeRepository()

        app.dependency_overrides[get_repository] = override_repository
        client = TestClient(app)

        response = client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('href="/articles/123"', response.text)
        self.assertIn(">View</a>", response.text)

        detail = client.get("/articles/123")
        self.assertEqual(detail.status_code, 200)
        self.assertIn("Speech AI Launch", detail.text)
        self.assertIn("Extracted content", detail.text)


if __name__ == "__main__":
    unittest.main()
