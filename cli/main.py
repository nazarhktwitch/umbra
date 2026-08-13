"""Umbra CLI."""

from __future__ import annotations

from pathlib import Path

import typer

from core.analyzer import scan_path
from core.pipeline import protect_path
from core.transforms.base import ObfuscationPass
from core.transforms.identity import IdentityPass
from core.transforms.rename.renamer import RenamePass
from core.transforms.strings.string_protect import StringProtectPass

app = typer.Typer(
    name="umbra",
    help="Open-source Python protection/obfuscation compiler.",
    no_args_is_help=True,
)


def _build_passes(
    no_rename: bool,
    no_strings: bool,
    identity: bool,
) -> list[ObfuscationPass]:
    if identity:
        return [IdentityPass()]
    passes: list[ObfuscationPass] = []
    if not no_rename:
        passes.append(RenamePass())
    if not no_strings:
        passes.append(StringProtectPass())
    return passes or [IdentityPass()]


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
    no_rename: bool = typer.Option(
        False,
        "--no-rename",
        help="Disable name renaming.",
    ),
    no_strings: bool = typer.Option(
        False,
        "--no-strings",
        help="Disable string protection.",
    ),
    identity: bool = typer.Option(
        False,
        "--identity",
        help="Parse and re-emit without any transformation.",
    ),
) -> None:
    """Protect a Python source tree."""
    if not source.is_dir():
        typer.echo(f"error: source is not a directory: {source}", err=True)
        raise typer.Exit(code=2)
    reports = protect_path(source, output, _build_passes(no_rename, no_strings, identity))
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
    """Scan a project for constructs that resist protection."""
    if source.is_file():
        root = source.parent
        scans = scan_path(root)
    elif source.is_dir():
        root = source
        scans = scan_path(root)
    else:
        typer.echo(f"error: path does not exist: {source}", err=True)
        raise typer.Exit(code=2)
    findings = [finding for scan in scans for finding in scan.findings]
    for scan in scans:
        for finding in scan.findings:
            rel = scan.source.relative_to(root)
            typer.echo(f"{rel}:{finding.line} {finding.kind}: {finding.detail}")
    typer.echo(
        f"{len(findings)} finding(s) across {len(scans)} module(s)"
    )


if __name__ == "__main__":
    app()