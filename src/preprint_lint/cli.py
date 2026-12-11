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
