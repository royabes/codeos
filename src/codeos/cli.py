"""CodeOS CLI — codeos command."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from codeos.generator import generate, write_claude_md
from codeos.scanner import scan

app = typer.Typer(
    name="codeos",
    help="Bootstrap any repo for agentic Claude Code development.",
    no_args_is_help=True,
)

console = Console()


@app.command()
def analyze(
    path: Annotated[Path, typer.Argument(help="Project directory to analyze")] = Path("."),
) -> None:
    """Analyze a project and show detected traits."""
    root = path.resolve()
    if not root.is_dir():
        console.print(f"[red]Error: {root} is not a directory[/red]")
        raise typer.Exit(code=1)

    m = scan(root)

    console.print(f"\n[bold]{m.project_name}[/bold]\n")

    # Detection table
    table = Table(title="Detected Traits", show_lines=True)
    table.add_column("Category", style="cyan", width=16)
    table.add_column("Value", style="bold")
    table.add_column("Confidence", justify="right", width=10)
    table.add_column("Evidence", style="dim")

    for category, detections in [
        ("Language", m.languages),
        ("Framework", m.frameworks),
        ("Pkg Manager", m.package_managers),
        ("Test Runner", m.test_runners),
        ("Linter", m.linters),
        ("Formatter", m.formatters),
        ("CI", m.ci_systems),
    ]:
        for d in detections:
            pct = f"{d.confidence:.0%}"
            evidence = "; ".join(d.evidence)
            table.add_row(category, d.value, pct, evidence)

    if m.structure:
        table.add_row("Structure", m.structure.value, f"{m.structure.confidence:.0%}", "; ".join(m.structure.evidence))

    console.print(table)

    # Commands
    c = m.commands
    if any([c.install, c.test, c.lint, c.format, c.build, c.dev]):
        console.print("\n[bold]Inferred Commands[/bold]")
        for label, cmd in [
            ("install", c.install),
            ("test", c.test),
            ("lint", c.lint),
            ("format", c.format),
            ("build", c.build),
            ("dev", c.dev),
        ]:
            if cmd:
                console.print(f"  [cyan]{label:<10}[/cyan] {cmd}")

    if m.has_existing_claude_md:
        console.print("\n[yellow]CLAUDE.md already exists — will merge managed sections[/yellow]")

    console.print()


@app.command()
def plan(
    path: Annotated[Path, typer.Argument(help="Project directory")] = Path("."),
) -> None:
    """Preview the CLAUDE.md that would be generated."""
    root = path.resolve()
    if not root.is_dir():
        console.print(f"[red]Error: {root} is not a directory[/red]")
        raise typer.Exit(code=1)

    m = scan(root)
    content = generate(m)

    console.print(f"\n[bold]Preview: CLAUDE.md for {m.project_name}[/bold]\n")
    console.print("─" * 60)
    console.print(content)
    console.print("─" * 60)
    console.print(f"\n[dim]{len(content)} chars, {content.count(chr(10))} lines[/dim]\n")


@app.command()
def init(
    path: Annotated[Path, typer.Argument(help="Project directory")] = Path("."),
    force: Annotated[bool, typer.Option("--force", "-f", help="Overwrite existing CLAUDE.md")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Skip confirmation")] = False,
) -> None:
    """Analyze project and generate CLAUDE.md."""
    root = path.resolve()
    if not root.is_dir():
        console.print(f"[red]Error: {root} is not a directory[/red]")
        raise typer.Exit(code=1)

    console.print(f"\n[bold]Scanning {root.name}...[/bold]\n")
    m = scan(root)

    # Show summary
    langs = ", ".join(d.value for d in m.languages) or "unknown"
    fws = ", ".join(d.value for d in m.frameworks) or "none"
    console.print(f"  Languages:  {langs}")
    console.print(f"  Frameworks: {fws}")
    console.print(f"  Structure:  {m.structure.value if m.structure else 'unknown'}")

    trait_count = sum(
        len(lst)
        for lst in [
            m.languages, m.frameworks, m.package_managers,
            m.test_runners, m.linters, m.formatters, m.ci_systems,
        ]
    )
    console.print(f"  Traits:     {trait_count} detected\n")

    if m.has_existing_claude_md and not force:
        console.print("[yellow]CLAUDE.md exists — managed sections will be updated[/yellow]")

    # Preview
    content = generate(m)
    console.print("[dim]Preview:[/dim]")
    console.print("─" * 50)
    # Show first 20 lines
    lines = content.split("\n")
    for line in lines[:20]:
        console.print(f"  {line}")
    if len(lines) > 20:
        console.print(f"  [dim]... ({len(lines) - 20} more lines)[/dim]")
    console.print("─" * 50)

    if not yes:
        confirm = typer.confirm("\nWrite CLAUDE.md?")
        if not confirm:
            console.print("[dim]Cancelled.[/dim]")
            raise typer.Exit()

    written = write_claude_md(root, m, force=force)
    console.print(f"\n[green]Written: {written}[/green]")


@app.command()
def doctor(
    path: Annotated[Path, typer.Argument(help="Project directory")] = Path("."),
) -> None:
    """Validate an existing CLAUDE.md setup."""
    root = path.resolve()
    claude_md = root / "CLAUDE.md"

    if not claude_md.exists():
        console.print("[red]No CLAUDE.md found. Run `codeos init` first.[/red]")
        raise typer.Exit(code=1)

    content = claude_md.read_text()
    issues = []
    good = []

    # Check managed blocks
    if "<!-- codeos:managed:begin -->" in content and "<!-- codeos:managed:end -->" in content:
        good.append("Managed blocks present")
    elif "<!-- codeos:managed:begin -->" in content or "<!-- codeos:managed:end -->" in content:
        issues.append("Incomplete managed blocks — missing begin or end sentinel")

    # Check commands section
    if "## Commands" in content:
        good.append("Commands section present")
    else:
        issues.append("No Commands section — Claude won't know how to build/test")

    # Check if commands actually work
    m = scan(root)
    if m.commands.test:
        good.append(f"Test command detected: {m.commands.test}")
    else:
        issues.append("No test command detected")

    # Report
    console.print(f"\n[bold]Doctor: {root.name}[/bold]\n")
    for item in good:
        console.print(f"  [green]OK[/green]  {item}")
    for item in issues:
        console.print(f"  [red]!!![/red]  {item}")

    if not issues:
        console.print("\n[green]All checks passed.[/green]")
    else:
        console.print(f"\n[yellow]{len(issues)} issue(s) found.[/yellow]")
    console.print()
