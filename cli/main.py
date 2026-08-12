"""Umbra CLI."""

from __future__ import annotations

from pathlib import Path

import typer

from core.pipeline import protect_path
from core.transforms.identity import IdentityPass

app = typer.Typer(
    name="umbra",
    help="Umbra: open-source Python protection/obfuscation compiler "
    "(free PyArmor alternative).",
    no_args_is_help=True,
)


@app.command()
def protect(
    source: Path = typer.Argument(
        ...,
        help="Directory containing the Python source to protect.",
    ),
    output: Path = typer.Option(
        Path("dist"),
        "--output",
        "-o",
        help="Directory to write the protected build to.",
    ),
) -> None:
    """Protect a Python source tree (identity pipeline)."""
    if not source.is_dir():
        typer.echo(f"error: source is not a directory: {source}", err=True)
        raise typer.Exit(code=2)
    reports = protect_path(source, output, [IdentityPass()])
    for report in reports:
        rel = report.source.relative_to(source)
        typer.echo(f"protected {rel}")
    typer.echo(f"wrote {len(reports)} module(s) to {output}")


@app.command()
def analyze(
    source: Path = typer.Argument(
        ...,
        help="Directory or module to analyze for protection compatibility.",
    ),
) -> None:
    """Analyze a project for protection compatibility."""
    typer.echo(
        f"analyze: compatibility analysis for {source} is not implemented yet.",
        err=True,
    )
    raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
