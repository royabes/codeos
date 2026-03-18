"""Project manifest — canonical intermediate representation.

Every detection result and generation input flows through this model.
"""

from __future__ import annotations

from pydantic import BaseModel


class Detection(BaseModel):
    """A single detected trait with confidence and evidence."""

    value: str
    confidence: float  # 0.0 to 1.0
    evidence: list[str]  # human-readable reasons


class Commands(BaseModel):
    """Detected project commands."""

    install: str | None = None
    test: str | None = None
    lint: str | None = None
    format: str | None = None
    build: str | None = None
    dev: str | None = None


class Manifest(BaseModel):
    """Complete project analysis — the product core.

    All generators read from this. All detectors write to this.
    """

    project_name: str
    languages: list[Detection] = []
    frameworks: list[Detection] = []
    package_managers: list[Detection] = []
    test_runners: list[Detection] = []
    linters: list[Detection] = []
    formatters: list[Detection] = []
    ci_systems: list[Detection] = []
    structure: Detection | None = None
    commands: Commands = Commands()
    src_dirs: list[str] = []
    config_files: list[str] = []
    has_existing_claude_md: bool = False
    unknowns: list[str] = []
