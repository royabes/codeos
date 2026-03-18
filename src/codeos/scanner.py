"""Heuristic project scanner — detects stack traits from filesystem evidence.

Uses file patterns, lockfiles, config files, and dependency names.
No AST parsing — fast and dependency-free.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from codeos.manifest import Commands, Detection, Manifest

# ── File pattern rules ──────────────────────────────────────────────────

LANGUAGE_SIGNALS: dict[str, list[tuple[str, float, str]]] = {
    # language: [(glob, confidence, evidence_text), ...]
    "python": [
        ("pyproject.toml", 0.95, "pyproject.toml found"),
        ("setup.py", 0.90, "setup.py found"),
        ("requirements.txt", 0.85, "requirements.txt found"),
        ("Pipfile", 0.85, "Pipfile found"),
        ("*.py", 0.70, ".py source files found"),
    ],
    "typescript": [
        ("tsconfig.json", 0.95, "tsconfig.json found"),
        ("*.ts", 0.70, ".ts source files found"),
        ("*.tsx", 0.75, ".tsx source files found"),
    ],
    "javascript": [
        ("package.json", 0.60, "package.json found"),
        ("*.js", 0.50, ".js source files found"),
        ("*.jsx", 0.65, ".jsx source files found"),
    ],
    "rust": [
        ("Cargo.toml", 0.95, "Cargo.toml found"),
        ("*.rs", 0.80, ".rs source files found"),
    ],
    "go": [
        ("go.mod", 0.95, "go.mod found"),
        ("*.go", 0.80, ".go source files found"),
    ],
    "java": [
        ("pom.xml", 0.95, "pom.xml found"),
        ("build.gradle", 0.95, "build.gradle found"),
        ("*.java", 0.75, ".java source files found"),
    ],
    "ruby": [
        ("Gemfile", 0.95, "Gemfile found"),
        ("*.rb", 0.70, ".rb source files found"),
    ],
}

FRAMEWORK_SIGNALS: dict[str, list[tuple[str, float, str]]] = {
    "fastapi": [
        ("**/main.py", 0.40, "main.py found"),  # boosted by dep check
    ],
    "django": [
        ("manage.py", 0.90, "manage.py found"),
    ],
    "flask": [],  # detected via dependencies
    "nextjs": [
        ("next.config.*", 0.95, "next.config found"),
        ("app/**/page.tsx", 0.80, "Next.js app router detected"),
        ("pages/**/*.tsx", 0.75, "Next.js pages router detected"),
    ],
    "react": [
        ("src/App.tsx", 0.80, "src/App.tsx found"),
        ("src/App.jsx", 0.80, "src/App.jsx found"),
    ],
    "vue": [
        ("vue.config.*", 0.90, "vue.config found"),
        ("*.vue", 0.75, ".vue files found"),
    ],
    "svelte": [
        ("svelte.config.*", 0.95, "svelte.config found"),
    ],
    "streamlit": [],  # detected via dependencies
}

PKG_MANAGER_SIGNALS: dict[str, list[tuple[str, float, str]]] = {
    "poetry": [
        ("poetry.lock", 0.98, "poetry.lock found"),
    ],
    "uv": [
        ("uv.lock", 0.98, "uv.lock found"),
    ],
    "pip": [
        ("requirements.txt", 0.70, "requirements.txt found"),
    ],
    "npm": [
        ("package-lock.json", 0.98, "package-lock.json found"),
    ],
    "pnpm": [
        ("pnpm-lock.yaml", 0.98, "pnpm-lock.yaml found"),
    ],
    "yarn": [
        ("yarn.lock", 0.98, "yarn.lock found"),
    ],
    "cargo": [
        ("Cargo.lock", 0.98, "Cargo.lock found"),
    ],
    "go-mod": [
        ("go.sum", 0.98, "go.sum found"),
    ],
}

TEST_RUNNER_SIGNALS: dict[str, list[tuple[str, float, str]]] = {
    "pytest": [
        ("pytest.ini", 0.98, "pytest.ini found"),
        ("conftest.py", 0.90, "conftest.py found"),
    ],
    "jest": [
        ("jest.config.*", 0.95, "jest.config found"),
    ],
    "vitest": [
        ("vitest.config.*", 0.95, "vitest.config found"),
    ],
    "playwright": [
        ("playwright.config.*", 0.95, "playwright.config found"),
    ],
    "mocha": [
        (".mocharc.*", 0.95, ".mocharc found"),
    ],
    "go-test": [
        ("*_test.go", 0.85, "_test.go files found"),
    ],
    "cargo-test": [
        ("Cargo.toml", 0.40, "Cargo.toml found (Rust has built-in tests)"),
    ],
}

LINTER_SIGNALS: dict[str, list[tuple[str, float, str]]] = {
    "ruff": [
        ("ruff.toml", 0.98, "ruff.toml found"),
    ],
    "eslint": [
        (".eslintrc*", 0.95, ".eslintrc found"),
        ("eslint.config.*", 0.95, "eslint.config found"),
    ],
    "flake8": [
        (".flake8", 0.95, ".flake8 found"),
    ],
    "mypy": [
        ("mypy.ini", 0.95, "mypy.ini found"),
    ],
    "biome": [
        ("biome.json", 0.98, "biome.json found"),
    ],
    "clippy": [],  # implicit with Rust
}

FORMATTER_SIGNALS: dict[str, list[tuple[str, float, str]]] = {
    "black": [
        ("pyproject.toml", 0.30, "pyproject.toml found"),  # boosted by dep check
    ],
    "prettier": [
        (".prettierrc*", 0.95, ".prettierrc found"),
    ],
    "ruff-format": [],  # detected via ruff config
}

CI_SIGNALS: dict[str, list[tuple[str, float, str]]] = {
    "github-actions": [
        (".github/workflows/*.yml", 0.98, ".github/workflows found"),
        (".github/workflows/*.yaml", 0.98, ".github/workflows found"),
    ],
    "gitlab-ci": [
        (".gitlab-ci.yml", 0.98, ".gitlab-ci.yml found"),
    ],
    "circleci": [
        (".circleci/config.yml", 0.98, ".circleci/config.yml found"),
    ],
}

# ── Dependency-based detection ──────────────────────────────────────────

PYTHON_DEP_FRAMEWORKS = {
    "fastapi": "fastapi",
    "flask": "flask",
    "django": "django",
    "streamlit": "streamlit",
    "fastmcp": "fastmcp",
}

PYTHON_DEP_TOOLS = {
    "pytest": ("test_runners", "pytest"),
    "ruff": ("linters", "ruff"),
    "black": ("formatters", "black"),
    "mypy": ("linters", "mypy"),
    "flake8": ("linters", "flake8"),
}

JS_DEP_FRAMEWORKS = {
    "next": "nextjs",
    "react": "react",
    "vue": "vue",
    "svelte": "svelte",
    "express": "express",
}


# ── Scanner ─────────────────────────────────────────────────────────────


def _glob_exists(root: Path, pattern: str) -> bool:
    """Check if any file matches a glob pattern relative to root."""
    # Handle directory patterns like "tests/"
    if pattern.endswith("/"):
        return (root / pattern.rstrip("/")).is_dir()
    return bool(list(root.glob(pattern))[:1])


def _detect_signals(
    root: Path,
    signal_map: dict[str, list[tuple[str, float, str]]],
) -> list[Detection]:
    """Run file-pattern detection for a signal map."""
    results: list[Detection] = []
    for name, signals in signal_map.items():
        evidence = []
        max_confidence = 0.0
        for pattern, confidence, reason in signals:
            if _glob_exists(root, pattern):
                evidence.append(reason)
                max_confidence = max(max_confidence, confidence)
        if evidence:
            results.append(
                Detection(value=name, confidence=max_confidence, evidence=evidence)
            )
    return results


def _read_python_deps(root: Path) -> set[str]:
    """Extract dependency names from pyproject.toml or requirements.txt."""
    deps: set[str] = set()

    pyproject = root / "pyproject.toml"
    if pyproject.exists():
        try:
            import tomllib

            data = tomllib.loads(pyproject.read_text())
            for dep in data.get("project", {}).get("dependencies", []):
                # "fastapi>=0.110.0" -> "fastapi"
                name = re.split(r"[>=<!\[;]", dep)[0].strip().lower()
                if name:
                    deps.add(name)
            # Also check tool sections
            for dep in (
                data.get("project", {}).get("optional-dependencies", {}).get("dev", [])
            ):
                name = re.split(r"[>=<!\[;]", dep)[0].strip().lower()
                if name:
                    deps.add(name)
        except Exception:
            pass

    req_txt = root / "requirements.txt"
    if req_txt.exists():
        try:
            for line in req_txt.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and not line.startswith("-"):
                    name = re.split(r"[>=<!\[;]", line)[0].strip().lower()
                    if name:
                        deps.add(name)
        except Exception:
            pass

    return deps


def _read_js_deps(root: Path) -> set[str]:
    """Extract dependency names from package.json."""
    deps: set[str] = set()
    pkg = root / "package.json"
    if pkg.exists():
        try:
            data = json.loads(pkg.read_text())
            for section in ("dependencies", "devDependencies", "peerDependencies"):
                deps.update(data.get(section, {}).keys())
        except Exception:
            pass
    return deps


def _detect_python_dep_traits(
    root: Path, deps: set[str]
) -> tuple[list[Detection], list[Detection], list[Detection]]:
    """Detect frameworks and tools from Python dependencies."""
    frameworks: list[Detection] = []
    test_runners: list[Detection] = []
    linters: list[Detection] = []
    formatters: list[Detection] = []

    for dep_name, framework in PYTHON_DEP_FRAMEWORKS.items():
        if dep_name in deps:
            frameworks.append(
                Detection(
                    value=framework,
                    confidence=0.90,
                    evidence=[f"{dep_name} in dependencies"],
                )
            )

    for dep_name, (category, tool) in PYTHON_DEP_TOOLS.items():
        if dep_name in deps:
            det = Detection(
                value=tool,
                confidence=0.85,
                evidence=[f"{dep_name} in dependencies"],
            )
            if category == "test_runners":
                test_runners.append(det)
            elif category == "linters":
                linters.append(det)
            elif category == "formatters":
                formatters.append(det)

    return frameworks, test_runners, linters


def _detect_js_dep_traits(deps: set[str]) -> list[Detection]:
    """Detect frameworks from JS dependencies."""
    frameworks: list[Detection] = []
    for dep_name, framework in JS_DEP_FRAMEWORKS.items():
        if dep_name in deps:
            frameworks.append(
                Detection(
                    value=framework,
                    confidence=0.85,
                    evidence=[f"{dep_name} in package.json"],
                )
            )
    return frameworks


def _detect_commands(root: Path, manifest: Manifest) -> Commands:
    """Infer project commands from detected tools and config files."""
    cmds = Commands()

    # Python
    pm_names = {d.value for d in manifest.package_managers}
    lang_names = {d.value for d in manifest.languages}
    test_names = {d.value for d in manifest.test_runners}

    if "python" in lang_names:
        if "poetry" in pm_names:
            cmds.install = "poetry install"
            prefix = "poetry run "
        elif "uv" in pm_names:
            cmds.install = "uv sync"
            prefix = "uv run "
        elif "pip" in pm_names:
            has_dev = (root / "pyproject.toml").exists() or (root / "setup.py").exists()
            cmds.install = "pip install -e '.[dev]'" if has_dev else "pip install -r requirements.txt"
            prefix = ""
        else:
            has_pyproject = (root / "pyproject.toml").exists()
            cmds.install = "pip install -e '.[dev]'" if has_pyproject else "pip install -e ."
            prefix = ""

        if "pytest" in test_names:
            cmds.test = f"{prefix}pytest tests/ -v"
        if any(d.value == "ruff" for d in manifest.linters):
            cmds.lint = f"{prefix}ruff check ."
            cmds.format = f"{prefix}ruff format ."

    # JavaScript/TypeScript
    if "typescript" in lang_names or "javascript" in lang_names:
        if "pnpm" in pm_names:
            cmds.install = "pnpm install"
        elif "yarn" in pm_names:
            cmds.install = "yarn install"
        elif "npm" in pm_names:
            cmds.install = "npm install"

        # Check package.json scripts
        pkg = root / "package.json"
        if pkg.exists():
            try:
                scripts = json.loads(pkg.read_text()).get("scripts", {})
                pm = "pnpm" if "pnpm" in pm_names else "yarn" if "yarn" in pm_names else "npm"
                run = f"{pm} run" if pm != "npm" else "npm run"
                if "test" in scripts:
                    cmds.test = f"{run} test"
                if "lint" in scripts:
                    cmds.lint = f"{run} lint"
                if "build" in scripts:
                    cmds.build = f"{run} build"
                if "dev" in scripts:
                    cmds.dev = f"{run} dev"
                if "format" in scripts:
                    cmds.format = f"{run} format"
            except Exception:
                pass

    # Rust
    if "rust" in lang_names:
        cmds.install = "cargo build"
        cmds.test = "cargo test"
        cmds.lint = "cargo clippy"
        cmds.format = "cargo fmt"
        cmds.build = "cargo build --release"

    # Go
    if "go" in lang_names:
        cmds.test = "go test ./..."
        cmds.build = "go build ./..."
        cmds.lint = "golangci-lint run" if (root / ".golangci.yml").exists() else None

    return cmds


def _detect_structure(root: Path) -> Detection | None:
    """Detect project structure type."""
    if (root / "src").is_dir():
        return Detection(value="src-layout", confidence=0.90, evidence=["src/ directory found"])
    if (root / "lib").is_dir():
        return Detection(value="lib-layout", confidence=0.80, evidence=["lib/ directory found"])
    if (root / "app").is_dir() and (root / "package.json").exists():
        return Detection(value="app-layout", confidence=0.85, evidence=["app/ directory with package.json"])
    if (root / "apps").is_dir() or (root / "packages").is_dir():
        return Detection(value="monorepo", confidence=0.90, evidence=["apps/ or packages/ directory found"])
    return Detection(value="flat", confidence=0.50, evidence=["no standard structure directory found"])


def _find_src_dirs(root: Path) -> list[str]:
    """Find likely source directories."""
    candidates = ["src", "lib", "app", "pkg", "cmd", "internal"]
    return [d for d in candidates if (root / d).is_dir()]


def _find_config_files(root: Path) -> list[str]:
    """Find configuration files present in the project."""
    configs = [
        "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt",
        "package.json", "tsconfig.json", "Cargo.toml", "go.mod",
        "Makefile", "justfile", "Dockerfile", "docker-compose.yml",
        ".env.example", ".editorconfig",
    ]
    return [c for c in configs if (root / c).exists()]


def _merge_detections(a: list[Detection], b: list[Detection]) -> list[Detection]:
    """Merge two detection lists, keeping highest confidence per value."""
    by_value: dict[str, Detection] = {}
    for det in a + b:
        existing = by_value.get(det.value)
        if existing is None or det.confidence > existing.confidence:
            merged_evidence = list(set(
                (existing.evidence if existing else []) + det.evidence
            ))
            by_value[det.value] = Detection(
                value=det.value,
                confidence=max(det.confidence, existing.confidence if existing else 0),
                evidence=merged_evidence,
            )
    return sorted(by_value.values(), key=lambda d: -d.confidence)


def scan(root: Path) -> Manifest:
    """Scan a project directory and produce a Manifest.

    Uses file-system heuristics only — no AST parsing, no network calls.
    """
    root = root.resolve()
    project_name = root.name

    # Phase 1: File-pattern detection
    languages = _detect_signals(root, LANGUAGE_SIGNALS)
    frameworks = _detect_signals(root, FRAMEWORK_SIGNALS)
    pkg_managers = _detect_signals(root, PKG_MANAGER_SIGNALS)
    test_runners = _detect_signals(root, TEST_RUNNER_SIGNALS)
    linters = _detect_signals(root, LINTER_SIGNALS)
    formatters = _detect_signals(root, FORMATTER_SIGNALS)
    ci_systems = _detect_signals(root, CI_SIGNALS)

    # Phase 2: Dependency-based detection
    python_deps = _read_python_deps(root)
    if python_deps:
        dep_fw, dep_test, dep_lint = _detect_python_dep_traits(root, python_deps)
        frameworks = _merge_detections(frameworks, dep_fw)
        test_runners = _merge_detections(test_runners, dep_test)
        linters = _merge_detections(linters, dep_lint)

    js_deps = _read_js_deps(root)
    if js_deps:
        dep_fw = _detect_js_dep_traits(js_deps)
        frameworks = _merge_detections(frameworks, dep_fw)

    # Check pyproject.toml [tool.*] sections for linter/formatter config
    pyproject = root / "pyproject.toml"
    if pyproject.exists():
        try:
            import tomllib

            data = tomllib.loads(pyproject.read_text())
            tool = data.get("tool", {})
            if "ruff" in tool:
                linters = _merge_detections(
                    linters,
                    [Detection(value="ruff", confidence=0.95, evidence=["[tool.ruff] in pyproject.toml"])],
                )
            if "black" in tool:
                formatters = _merge_detections(
                    formatters,
                    [Detection(value="black", confidence=0.95, evidence=["[tool.black] in pyproject.toml"])],
                )
            if "mypy" in tool:
                linters = _merge_detections(
                    linters,
                    [Detection(value="mypy", confidence=0.95, evidence=["[tool.mypy] in pyproject.toml"])],
                )
            if "pytest" in tool or "pytest" in data.get("tool", {}).get("pytest", {}).get("ini_options", {}):
                test_runners = _merge_detections(
                    test_runners,
                    [Detection(value="pytest", confidence=0.95, evidence=["[tool.pytest] in pyproject.toml"])],
                )
        except Exception:
            pass

    # Build initial manifest for command detection
    manifest = Manifest(
        project_name=project_name,
        languages=languages,
        frameworks=frameworks,
        package_managers=pkg_managers,
        test_runners=test_runners,
        linters=linters,
        formatters=formatters,
        ci_systems=ci_systems,
        structure=_detect_structure(root),
        src_dirs=_find_src_dirs(root),
        config_files=_find_config_files(root),
        has_existing_claude_md=(root / "CLAUDE.md").exists(),
    )

    # Phase 3: Command inference
    manifest.commands = _detect_commands(root, manifest)

    return manifest
