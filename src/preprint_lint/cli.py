"""Command-line entry point."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _dist_version
from pathlib import Path
from typing import Literal

import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from .audit import CHECKS, Format, resolve_paper, run_full_audit, write_report
from .bib.verifier import SOURCES
from .report import render
from .schemas import Severity

app = typer.Typer(no_args_is_help=True, help="Audit ML and robotics papers.")


def installed_version() -> str:
    """Return the installed distribution version, falling back to the source version."""
    try:
        return _dist_version("preprint-lint")
    except PackageNotFoundError:
        return __version__


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"preprint-lint {installed_version()}")
        raise typer.Exit()


@app.callback()
def _main(
    show_version: bool = typer.Option(
        False, "--version", "-V", callback=_version_callback, is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """Audit ML and robotics papers."""


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(installed_version())


@app.command()
def mcp() -> None:
    """Start the stdio MCP server."""
    from .mcp_server import main

    main()


@app.command("audit", help="Run all three checks.")
@app.command("bib", help="Check citations and bibliography metadata.")
@app.command("tables", help="Compare tables and prose against local logs.")
@app.command("refs", help="Check references, notation and assets.")
def audit(
    ctx: typer.Context,
    paper: Path,
    main: Path | None = typer.Option(None, help="Main .tex file relative to the paper directory."),
    format: Format = "markdown",
    output: Path | None = None,
    strict_doi: bool = typer.Option(False, "--strict-doi", help="Warn on every missing DOI."),
    offline: bool = typer.Option(False, "--offline", help="Skip metadata lookups."),
    cache_dir: Path = Path(".preprint-lint-cache"),
    fail_on: Literal["error", "warning", "never"] = "error",
    logs: list[Path] | None = typer.Option(None, exists=True, help="Repeat for each log or directory."),
    tolerance: float = typer.Option(1.0, help="Rounding tolerance in last-place units."),
    sources: str = typer.Option(",".join(sorted(SOURCES)), help="Comma-separated bibliography services."),
    paper_root: Path | None = typer.Option(None, hidden=True),
) -> None:
    disabled: set[str] = set()
    name = ctx.info_name or "audit"
    try:
        if paper_root is not None:
            main, paper = main or paper, paper_root
        root, target = resolve_paper(paper, main)
        report = run_full_audit(
            root, target, logs=logs or None, strict_doi=strict_doi, offline=offline, cache_dir=cache_dir,
            sources={s.strip() for s in sources.split(",")}, rounding_tolerance=tolerance,
            checks=CHECKS if name == "audit" else (name,), disabled_sources=disabled,
        )
        content = render(report, format)
        if output:
            write_report(output, content, report, root)
        else:
            typer.echo(content, nl=not content.endswith("\n"))
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    console = Console(stderr=True)
    if disabled:
        console.print(f"Disabled after repeated failures: {', '.join(sorted(disabled))}")
    counts = report.summary
    table = Table("Errors", "Warnings", "Infos")
    table.add_row(str(counts.errors), str(counts.warnings), str(counts.infos))
    console.print(table)
    highest = report.max_severity()
    if fail_on != "never" and highest and highest.rank >= Severity(fail_on).rank:
        raise typer.Exit(1)
