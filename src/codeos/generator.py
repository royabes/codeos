"""CLAUDE.md generator — composable trait snippets with managed blocks.

Generates a project-specific CLAUDE.md from a Manifest.
Uses sentinel comments to mark managed sections for safe re-runs.
"""

from __future__ import annotations

from pathlib import Path

from codeos.manifest import Manifest

SENTINEL_BEGIN = "<!-- codeos:managed:begin -->"
SENTINEL_END = "<!-- codeos:managed:end -->"


def _section(title: str, content: str) -> str:
    """Format a section with title."""
    return f"## {title}\n\n{content}\n"


def _commands_section(m: Manifest) -> str:
    """Generate the commands section."""
    lines = ["```bash"]
    c = m.commands
    if c.install:
        lines.append(f"{c.install:<40s} # Install dependencies")
    if c.test:
        lines.append(f"{c.test:<40s} # Run tests")
    if c.lint:
        lines.append(f"{c.lint:<40s} # Lint")
    if c.format:
        lines.append(f"{c.format:<40s} # Format")
    if c.build:
        lines.append(f"{c.build:<40s} # Build")
    if c.dev:
        lines.append(f"{c.dev:<40s} # Dev server")
    lines.append("```")
    return "\n".join(lines)


def _stack_section(m: Manifest) -> str:
    """Generate the tech stack section."""
    parts = []
    if m.languages:
        langs = ", ".join(d.value.title() for d in m.languages)
        parts.append(f"- **Languages**: {langs}")
    if m.frameworks:
        fws = ", ".join(d.value for d in m.frameworks)
        parts.append(f"- **Frameworks**: {fws}")
    if m.package_managers:
        pms = ", ".join(d.value for d in m.package_managers)
        parts.append(f"- **Package Manager**: {pms}")
    if m.test_runners:
        trs = ", ".join(d.value for d in m.test_runners)
        parts.append(f"- **Testing**: {trs}")
    if m.linters:
        lints = ", ".join(d.value for d in m.linters)
        parts.append(f"- **Linting**: {lints}")
    if m.formatters:
        fmts = ", ".join(d.value for d in m.formatters)
        parts.append(f"- **Formatting**: {fmts}")
    if m.ci_systems:
        cis = ", ".join(d.value for d in m.ci_systems)
        parts.append(f"- **CI**: {cis}")
    return "\n".join(parts) if parts else "Not detected."


def _structure_section(m: Manifest) -> str:
    """Generate the project structure section."""
    lines = []
    if m.structure:
        lines.append(f"Layout: **{m.structure.value}**")
    if m.src_dirs:
        lines.append(f"Source directories: `{'`, `'.join(m.src_dirs)}`")
    if m.config_files:
        lines.append(f"Config files: `{'`, `'.join(m.config_files)}`")
    return "\n".join(lines) if lines else "Standard layout."


def _conventions_section(m: Manifest) -> str:
    """Generate conventions based on detected traits."""
    rules = []

    # Python conventions
    lang_names = {d.value for d in m.languages}
    if "python" in lang_names:
        if any(d.value == "ruff" for d in m.linters):
            rules.append("- Run `ruff check` before committing")
        if any(d.value == "mypy" for d in m.linters):
            rules.append("- Ensure type annotations pass `mypy`")
        if any(d.value == "pytest" for d in m.test_runners):
            rules.append("- Write tests in `tests/` using pytest")
            rules.append("- Run the full test suite before considering work complete")

    # JS/TS conventions
    if "typescript" in lang_names:
        rules.append("- Maintain strict TypeScript — avoid `any` types")
    if any(d.value == "eslint" for d in m.linters):
        rules.append("- Code must pass ESLint without warnings")
    if any(d.value == "prettier" for d in m.formatters):
        rules.append("- Format with Prettier before committing")

    # Rust conventions
    if "rust" in lang_names:
        rules.append("- Run `cargo clippy` and `cargo test` before committing")
        rules.append("- No `unwrap()` in production code — use proper error handling")

    # Go conventions
    if "go" in lang_names:
        rules.append("- Run `go vet` and `go test ./...` before committing")

    # Framework-specific
    fw_names = {d.value for d in m.frameworks}
    if "fastapi" in fw_names:
        rules.append("- Use Pydantic models for request/response validation")
        rules.append("- Async endpoints where possible")
    if "nextjs" in fw_names:
        rules.append("- Use App Router patterns (layout.tsx, page.tsx)")
        rules.append("- Prefer Server Components; use 'use client' only when needed")
    if "django" in fw_names:
        rules.append("- Follow Django project conventions (apps, models, views)")
        rules.append("- Run migrations after model changes")

    # General
    rules.append("- Never commit secrets, API keys, or .env files")
    rules.append("- Prefer editing existing files over creating new ones")

    return "\n".join(rules) if rules else "- Follow standard project conventions"


def generate(m: Manifest) -> str:
    """Generate a complete CLAUDE.md from a Manifest."""
    sections = [
        f"# {m.project_name}\n",
        SENTINEL_BEGIN,
        "",
        _section("Commands", _commands_section(m)),
        _section("Tech Stack", _stack_section(m)),
        _section("Project Structure", _structure_section(m)),
        _section("Conventions", _conventions_section(m)),
        SENTINEL_END,
    ]
    return "\n".join(sections)


def merge_with_existing(existing: str, generated: str) -> str:
    """Merge generated content into an existing CLAUDE.md.

    Replaces content between sentinel comments. Preserves everything
    outside the managed block.
    """
    # Extract the managed block from generated content
    gen_start = generated.find(SENTINEL_BEGIN)
    gen_end = generated.find(SENTINEL_END)
    if gen_start == -1 or gen_end == -1:
        return generated
    managed_block = generated[gen_start : gen_end + len(SENTINEL_END)]

    # If existing has sentinels, replace the managed block
    ex_start = existing.find(SENTINEL_BEGIN)
    ex_end = existing.find(SENTINEL_END)
    if ex_start != -1 and ex_end != -1:
        return (
            existing[:ex_start]
            + managed_block
            + existing[ex_end + len(SENTINEL_END) :]
        )

    # No existing sentinels — prepend managed block before existing content
    # Skip the title line if it matches
    lines = existing.split("\n")
    title_line = f"# {m.project_name}" if hasattr(m, "project_name") else ""

    return generated + "\n\n" + existing


def write_claude_md(root: Path, m: Manifest, *, force: bool = False) -> str:
    """Write CLAUDE.md to disk. Returns the path written.

    If CLAUDE.md exists and has managed blocks, updates only the managed section.
    If force=True, overwrites entirely.
    """
    target = root / "CLAUDE.md"
    content = generate(m)

    if target.exists() and not force:
        existing = target.read_text()
        content = merge_with_existing(existing, content)

    target.write_text(content)
    return str(target)
