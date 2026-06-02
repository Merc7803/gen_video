from __future__ import annotations

import pathlib
import tomllib
import unittest

import yaml


ROOT = pathlib.Path(__file__).resolve().parents[1]


class PreCommitSetupTests(unittest.TestCase):
    def test_python_toolchain_declares_pre_commit(self) -> None:
        config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

        self.assertIn("pre-commit>=4.0", config["project"]["optional-dependencies"]["dev"])

    def test_config_runs_repository_lint_and_secret_scan(self) -> None:
        config = yaml.safe_load(
            (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
        )
        hooks = config["repos"][0]["hooks"]
        hooks_by_id = {hook["id"]: hook for hook in hooks}

        self.assertEqual("local", config["repos"][0]["repo"])
        self.assertIn("repository-lint", hooks_by_id)
        self.assertIn("check-secrets", hooks_by_id)
        self.assertIn("scripts/lint.ps1", hooks_by_id["repository-lint"]["entry"])
        self.assertIn(
            "scripts/check-secrets.ps1", hooks_by_id["check-secrets"]["entry"]
        )
        self.assertIn("-IncludeWorkingTree", hooks_by_id["check-secrets"]["entry"])
        for hook in hooks:
            self.assertEqual("system", hook["language"])
            self.assertFalse(hook["pass_filenames"])
            self.assertTrue(hook["always_run"])

    def test_readme_documents_pre_commit_setup(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")

        self.assertIn("pre-commit.exe install", readme)
        self.assertIn("pre-commit.exe run --all-files", readme)


if __name__ == "__main__":
    unittest.main()
