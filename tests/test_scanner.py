"""Tests for the project scanner."""

import json
from pathlib import Path

import pytest

from codeos.scanner import scan


@pytest.fixture
def tmp_project(tmp_path):
    """Create a minimal project directory."""
    return tmp_path


class TestLanguageDetection:
    def test_detects_python_from_pyproject(self, tmp_project):
        (tmp_project / "pyproject.toml").write_text('[project]\nname = "test"')
        m = scan(tmp_project)
        assert any(d.value == "python" for d in m.languages)

    def test_detects_python_from_requirements(self, tmp_project):
        (tmp_project / "requirements.txt").write_text("flask>=2.0")
        m = scan(tmp_project)
        assert any(d.value == "python" for d in m.languages)

    def test_detects_typescript_from_tsconfig(self, tmp_project):
        (tmp_project / "tsconfig.json").write_text("{}")
        m = scan(tmp_project)
        assert any(d.value == "typescript" for d in m.languages)

    def test_detects_rust_from_cargo(self, tmp_project):
        (tmp_project / "Cargo.toml").write_text("[package]\nname = 'test'")
        m = scan(tmp_project)
        assert any(d.value == "rust" for d in m.languages)

    def test_detects_go_from_gomod(self, tmp_project):
        (tmp_project / "go.mod").write_text("module test")
        m = scan(tmp_project)
        assert any(d.value == "go" for d in m.languages)

    def test_no_language_in_empty_dir(self, tmp_project):
        m = scan(tmp_project)
        assert m.languages == []


class TestFrameworkDetection:
    def test_detects_nextjs_from_config(self, tmp_project):
        (tmp_project / "next.config.js").write_text("module.exports = {}")
        (tmp_project / "package.json").write_text('{"dependencies":{"next":"14"}}')
        m = scan(tmp_project)
        assert any(d.value == "nextjs" for d in m.frameworks)

    def test_detects_django_from_manage_py(self, tmp_project):
        (tmp_project / "manage.py").write_text("#!/usr/bin/env python")
        m = scan(tmp_project)
        assert any(d.value == "django" for d in m.frameworks)

    def test_detects_fastapi_from_deps(self, tmp_project):
        (tmp_project / "pyproject.toml").write_text(
            '[project]\nname = "x"\ndependencies = ["fastapi>=0.110"]'
        )
        m = scan(tmp_project)
        assert any(d.value == "fastapi" for d in m.frameworks)

    def test_no_django_from_random_settings_py(self, tmp_project):
        """settings.py alone should not trigger Django detection."""
        (tmp_project / "settings.py").write_text("DEBUG = True")
        m = scan(tmp_project)
        assert not any(d.value == "django" for d in m.frameworks)


class TestPackageManagerDetection:
    def test_detects_poetry_from_lockfile(self, tmp_project):
        (tmp_project / "poetry.lock").write_text("")
        m = scan(tmp_project)
        assert any(d.value == "poetry" for d in m.package_managers)

    def test_detects_pnpm_from_lockfile(self, tmp_project):
        (tmp_project / "pnpm-lock.yaml").write_text("")
        m = scan(tmp_project)
        assert any(d.value == "pnpm" for d in m.package_managers)

    def test_detects_npm_from_lockfile(self, tmp_project):
        (tmp_project / "package-lock.json").write_text("{}")
        m = scan(tmp_project)
        assert any(d.value == "npm" for d in m.package_managers)

    def test_detects_uv_from_lockfile(self, tmp_project):
        (tmp_project / "uv.lock").write_text("")
        m = scan(tmp_project)
        assert any(d.value == "uv" for d in m.package_managers)


class TestTestRunnerDetection:
    def test_detects_pytest_from_ini(self, tmp_project):
        (tmp_project / "pytest.ini").write_text("[pytest]")
        m = scan(tmp_project)
        assert any(d.value == "pytest" for d in m.test_runners)

    def test_detects_pytest_from_conftest(self, tmp_project):
        (tmp_project / "conftest.py").write_text("")
        m = scan(tmp_project)
        assert any(d.value == "pytest" for d in m.test_runners)

    def test_detects_pytest_from_deps(self, tmp_project):
        (tmp_project / "pyproject.toml").write_text(
            '[project]\nname = "x"\ndependencies = ["pytest>=8.0"]'
        )
        m = scan(tmp_project)
        assert any(d.value == "pytest" for d in m.test_runners)

    def test_detects_vitest_from_config(self, tmp_project):
        (tmp_project / "vitest.config.ts").write_text("")
        m = scan(tmp_project)
        assert any(d.value == "vitest" for d in m.test_runners)

    def test_detects_playwright_from_config(self, tmp_project):
        (tmp_project / "playwright.config.ts").write_text("")
        m = scan(tmp_project)
        assert any(d.value == "playwright" for d in m.test_runners)


class TestLinterDetection:
    def test_detects_ruff_from_toml(self, tmp_project):
        (tmp_project / "ruff.toml").write_text("")
        m = scan(tmp_project)
        assert any(d.value == "ruff" for d in m.linters)

    def test_detects_ruff_from_pyproject_tool(self, tmp_project):
        (tmp_project / "pyproject.toml").write_text(
            '[project]\nname = "x"\n[tool.ruff]\nline-length = 88'
        )
        m = scan(tmp_project)
        assert any(d.value == "ruff" for d in m.linters)

    def test_detects_eslint_from_config(self, tmp_project):
        (tmp_project / "eslint.config.js").write_text("")
        m = scan(tmp_project)
        assert any(d.value == "eslint" for d in m.linters)


class TestCommandInference:
    def test_python_poetry_commands(self, tmp_project):
        (tmp_project / "pyproject.toml").write_text(
            '[project]\nname = "x"\ndependencies = ["pytest"]\n[tool.ruff]'
        )
        (tmp_project / "poetry.lock").write_text("")
        m = scan(tmp_project)
        assert m.commands.install == "poetry install"
        assert m.commands.test == "poetry run pytest tests/ -v"
        assert m.commands.lint == "poetry run ruff check ."

    def test_js_npm_commands(self, tmp_project):
        (tmp_project / "package.json").write_text(json.dumps({
            "scripts": {"test": "vitest", "lint": "eslint .", "build": "next build", "dev": "next dev"},
        }))
        (tmp_project / "package-lock.json").write_text("{}")
        m = scan(tmp_project)
        assert m.commands.install == "npm install"
        assert m.commands.test == "npm run test"
        assert m.commands.lint == "npm run lint"
        assert m.commands.build == "npm run build"
        assert m.commands.dev == "npm run dev"

    def test_rust_commands(self, tmp_project):
        (tmp_project / "Cargo.toml").write_text("[package]\nname = 'test'")
        m = scan(tmp_project)
        assert m.commands.test == "cargo test"
        assert m.commands.lint == "cargo clippy"

    def test_go_commands(self, tmp_project):
        (tmp_project / "go.mod").write_text("module test")
        m = scan(tmp_project)
        assert m.commands.test == "go test ./..."


class TestStructureDetection:
    def test_detects_src_layout(self, tmp_project):
        (tmp_project / "src").mkdir()
        m = scan(tmp_project)
        assert m.structure.value == "src-layout"

    def test_detects_monorepo(self, tmp_project):
        (tmp_project / "packages").mkdir()
        m = scan(tmp_project)
        assert m.structure.value == "monorepo"

    def test_detects_flat(self, tmp_project):
        m = scan(tmp_project)
        assert m.structure.value == "flat"


class TestManifest:
    def test_project_name_from_dir(self, tmp_project):
        m = scan(tmp_project)
        assert m.project_name == tmp_project.name

    def test_detects_existing_claude_md(self, tmp_project):
        (tmp_project / "CLAUDE.md").write_text("# Project")
        m = scan(tmp_project)
        assert m.has_existing_claude_md is True

    def test_no_claude_md(self, tmp_project):
        m = scan(tmp_project)
        assert m.has_existing_claude_md is False

    def test_confidence_ordering(self, tmp_project):
        """Higher-confidence detections should come first."""
        (tmp_project / "pyproject.toml").write_text(
            '[project]\nname = "x"\ndependencies = ["fastapi", "pytest", "ruff"]'
        )
        (tmp_project / "conftest.py").write_text("")
        m = scan(tmp_project)
        # pytest should have high confidence (conftest + deps)
        pytest_det = next(d for d in m.test_runners if d.value == "pytest")
        assert pytest_det.confidence >= 0.85
