from __future__ import annotations

import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
README_PATH = PROJECT_ROOT / "README.md"
SCHEMAS_README_PATH = PROJECT_ROOT / "schemas" / "README.md"


class MvpDocumentationTests(unittest.TestCase):
    def test_source_card_todo_is_marked_done_in_readme(self) -> None:
        readme = README_PATH.read_text(encoding="utf-8")

        self.assertIn(
            "- [x] Thêm source card bắt buộc cho mọi scene dùng claim thực tế",
            readme,
        )

    def test_schema_docs_describe_source_card_requirement(self) -> None:
        schemas_readme = SCHEMAS_README_PATH.read_text(encoding="utf-8")

        self.assertIn(
            "Scene có `claims_ref[]` không rỗng phải có `source_card`",
            schemas_readme,
        )


if __name__ == "__main__":
    unittest.main()
