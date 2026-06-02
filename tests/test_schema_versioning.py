from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = PROJECT_ROOT / "schemas" / "v1" / "schema-envelope.schema.json"
SCHEMA_DOC_PATH = PROJECT_ROOT / "schemas" / "README.md"


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def validate_envelope(schema: dict[str, Any], payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    required = schema.get("required", [])
    for field in required:
        if field not in payload:
            errors.append(f"missing required field: {field}")

    properties = schema.get("properties", {})
    if schema.get("additionalProperties") is False:
        for field in payload:
            if field not in properties:
                errors.append(f"unexpected field: {field}")

    version_schema = properties.get("schema_version", {})
    if "schema_version" in payload and payload["schema_version"] != version_schema.get("const"):
        errors.append("schema_version does not match the schema major version")

    return errors


class SchemaVersioningTests(unittest.TestCase):
    def test_v1_schema_envelope_uses_draft_2020_12_and_versioned_id(self) -> None:
        schema = load_schema()

        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(
            schema["$id"],
            "urn:gen-video:schemas:v1:schema-envelope",
        )

    def test_v1_schema_envelope_requires_major_version_one(self) -> None:
        schema = load_schema()

        self.assertIn("schema_version", schema["required"])
        self.assertEqual(schema["properties"]["schema_version"]["const"], "1")

    def test_v1_schema_envelope_accepts_version_one_payload(self) -> None:
        schema = load_schema()

        self.assertEqual(validate_envelope(schema, {"schema_version": "1"}), [])

    def test_v1_schema_envelope_rejects_missing_or_wrong_version(self) -> None:
        schema = load_schema()

        self.assertIn("missing required field", validate_envelope(schema, {})[0])
        self.assertIn(
            "does not match",
            validate_envelope(schema, {"schema_version": "2"})[0],
        )

    def test_v1_schema_envelope_rejects_unknown_fields(self) -> None:
        schema = load_schema()

        self.assertIn(
            "unexpected field",
            validate_envelope(schema, {"schema_version": "1", "extra": True})[0],
        )

    def test_schema_versioning_policy_is_documented(self) -> None:
        documentation = SCHEMA_DOC_PATH.read_text(encoding="utf-8")

        self.assertIn("schemas/v1/", documentation)
        self.assertIn("schema_version", documentation)
        self.assertIn("breaking change", documentation.lower())

    def test_schema_versioning_policy_requires_domain_schemas_to_mirror_envelope(self) -> None:
        documentation = SCHEMA_DOC_PATH.read_text(encoding="utf-8")

        self.assertIn("mirror", documentation.lower())
        self.assertNotIn("compose", documentation.lower())


if __name__ == "__main__":
    unittest.main()
