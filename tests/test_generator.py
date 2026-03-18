"""Tests for the CLAUDE.md generator."""

from codeos.generator import (
    SENTINEL_BEGIN,
    SENTINEL_END,
    generate,
    merge_with_existing,
)
from codeos.manifest import Commands, Detection, Manifest


def _make_manifest(**overrides) -> Manifest:
    """Create a test manifest with defaults."""
    defaults = {
        "project_name": "test-project",
        "languages": [Detection(value="python", confidence=0.95, evidence=["pyproject.toml"])],
        "frameworks": [],
        "package_managers": [],
        "test_runners": [Detection(value="pytest", confidence=0.90, evidence=["conftest.py"])],
        "linters": [Detection(value="ruff", confidence=0.95, evidence=["ruff.toml"])],
        "formatters": [],
        "ci_systems": [],
        "commands": Commands(
            install="pip install -e '.[dev]'",
            test="pytest tests/ -v",
            lint="ruff check .",
        ),
    }
    defaults.update(overrides)
    return Manifest(**defaults)


class TestGenerate:
    def test_contains_project_name(self):
        m = _make_manifest()
        out = generate(m)
        assert "# test-project" in out

    def test_contains_managed_blocks(self):
        m = _make_manifest()
        out = generate(m)
        assert SENTINEL_BEGIN in out
        assert SENTINEL_END in out

    def test_contains_commands(self):
        m = _make_manifest()
        out = generate(m)
        assert "pytest tests/ -v" in out
        assert "pip install" in out

    def test_contains_stack(self):
        m = _make_manifest()
        out = generate(m)
        assert "Python" in out
        assert "pytest" in out
        assert "ruff" in out

    def test_contains_conventions(self):
        m = _make_manifest()
        out = generate(m)
        assert "ruff check" in out
        assert "Never commit secrets" in out

    def test_nextjs_conventions(self):
        m = _make_manifest(
            languages=[Detection(value="typescript", confidence=0.95, evidence=["tsconfig"])],
            frameworks=[Detection(value="nextjs", confidence=0.95, evidence=["next.config"])],
            linters=[Detection(value="eslint", confidence=0.95, evidence=[".eslintrc"])],
        )
        out = generate(m)
        assert "App Router" in out
        assert "Server Components" in out
        assert "strict TypeScript" in out
        assert "ESLint" in out

    def test_rust_conventions(self):
        m = _make_manifest(
            languages=[Detection(value="rust", confidence=0.95, evidence=["Cargo.toml"])],
            test_runners=[],
            linters=[],
        )
        out = generate(m)
        assert "cargo clippy" in out
        assert "unwrap()" in out


class TestMerge:
    def test_replaces_managed_block(self):
        existing = (
            "# My Project\n\n"
            "Custom notes here.\n\n"
            f"{SENTINEL_BEGIN}\n"
            "## Old Commands\nold stuff\n"
            f"{SENTINEL_END}\n\n"
            "## My Custom Section\nKeep this!"
        )
        m = _make_manifest()
        generated = generate(m)
        result = merge_with_existing(existing, generated)

        assert "Custom notes here." in result
        assert "My Custom Section" in result
        assert "Keep this!" in result
        assert "pytest tests/ -v" in result
        assert "Old Commands" not in result
        assert "old stuff" not in result

    def test_preserves_content_outside_blocks(self):
        existing = (
            "# Project\n\n"
            f"{SENTINEL_BEGIN}\nold\n{SENTINEL_END}\n\n"
            "## Do Not Delete\nImportant content"
        )
        m = _make_manifest()
        generated = generate(m)
        result = merge_with_existing(existing, generated)

        assert "Do Not Delete" in result
        assert "Important content" in result
