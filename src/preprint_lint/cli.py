"""Command-line entry point."""

import typer

from . import __version__

app = typer.Typer(no_args_is_help=True)


@app.callback()
def main() -> None:
    """Audit ML and robotics papers."""


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(__version__)


@app.command()
def bib(
    main_tex: str,
    paper_root: str = ".",
    offline: bool = False,
    sources: str = typer.Option(
        "crossref,arxiv,dblp,semantic_scholar", help="Comma-separated metadata sources."
    ),
) -> None:
    """Audit the bibliography and print issues as JSON."""
    from pathlib import Path

    from pydantic import TypeAdapter

    from .bib.verifier import SOURCES, run_bib_audit
    from .schemas import CitationIssue

    selected = {name.strip() for name in sources.split(",")}
    if unknown := selected - SOURCES:
        raise typer.BadParameter(f"Unknown sources: {sorted(unknown)}")
    disabled: set[str] = set()
    issues = run_bib_audit(
        Path(paper_root), Path(main_tex), offline, sources=selected, disabled_sources=disabled
    )
    if disabled:
        typer.echo(f"Disabled after repeated failures: {', '.join(sorted(disabled))}", err=True)
    typer.echo(TypeAdapter(list[CitationIssue]).dump_json(issues).decode())
