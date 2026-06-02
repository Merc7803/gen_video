import json
import pathlib
import tomllib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class LintSetupTests(unittest.TestCase):
    def test_node_toolchain_declares_lint_commands_and_dependencies(self) -> None:
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))

        self.assertTrue(package["private"])
        for script in ("lint", "lint:typescript", "lint:json", "lint:markdown"):
            self.assertIn("scripts/lint.ps1", package["scripts"][script])
        self.assertIn("eslint", package["devDependencies"])
        self.assertIn("typescript-eslint", package["devDependencies"])
        self.assertIn("markdownlint-cli2", package["devDependencies"])
        self.assertIn("prettier", package["devDependencies"])

    def test_python_toolchain_declares_ruff(self) -> None:
        config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

        self.assertIn("ruff>=0.11", config["project"]["optional-dependencies"]["dev"])
        self.assertEqual(100, config["tool"]["ruff"]["line-length"])

    def test_lint_configuration_files_exist(self) -> None:
        self.assertTrue((ROOT / "eslint.config.mjs").is_file())
        self.assertTrue((ROOT / ".markdownlint.json").is_file())

    def test_repository_exposes_one_powershell_lint_command(self) -> None:
        script = (ROOT / "scripts" / "lint.ps1").read_text(encoding="utf-8")

        self.assertIn("git -C $ProjectRoot -c core.quotepath=false ls-files", script)
        self.assertIn("core.quotepath=false", script)
        self.assertIn("--others", script)
        self.assertIn("--exclude-standard", script)
        self.assertIn("ruff check", script)
        self.assertIn("eslint", script)
        self.assertIn("prettier", script)
        self.assertIn("markdownlint-cli2", script)

    def test_node_modules_are_ignored(self) -> None:
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

        self.assertIn("node_modules/", gitignore)


if __name__ == "__main__":
    unittest.main()
