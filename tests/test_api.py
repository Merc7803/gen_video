import unittest

from fastapi.testclient import TestClient

from crawling_agent.api.app import create_app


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


if __name__ == "__main__":
    unittest.main()
