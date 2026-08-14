"""Umbra CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path

import typer

from core.analyzer import scan_path
from core.packager import build_encrypted, build_onefile, write_pyinstaller_spec
from core.pipeline import protect_path
from core.transforms.arithmetic import ArithmeticPass
from core.transforms.base import ObfuscationPass
from core.transforms.constants import ConstantsPass
from core.transforms.control_flow import ControlFlowPass
from core.transforms.identity import IdentityPass
from core.transforms.imports import ImportAliasPass
from core.transforms.junk import JunkPass
from core.transforms.optin import OptInPass
from core.transforms.rename.renamer import RenamePass
from core.transforms.split import SplitPass
from core.transforms.strings.string_protect import StringProtectPass
from core.transforms.vm import VMPass
from plugins import load_one

app = typer.Typer(
    name="umbra",
    help="Open-source Python protection/obfuscation compiler.",
    no_args_is_help=True,
)


def _key_from_env(var: str) -> bytes:
    """Read a 32-byte AES key from an environment variable (64 hex chars)."""
    raw = os.environ.get(var)
    if raw is None:
        typer.echo(f"error: environment variable {var!r} is not set", err=True)
        raise typer.Exit(code=2)
    try:
        key = bytes.fromhex(raw)
    except ValueError:
        key = b""
    if len(key) != 32:
        typer.echo(
            f"error: {var!r} must contain exactly 32 bytes as 64 hex characters",
            err=True,
        )
        raise typer.Exit(code=2)
    return key


def _pick_entry(output: Path, entries: frozenset[str]) -> Path | None:
    """Choose the frozen entry module: ``main.py`` preferred, else any entry."""
    for candidate in sorted(entries):
        if candidate.split("/")[-1] == "main.py":
            path = output / candidate
            if path.is_file():
                return path
    for candidate in sorted(entries):
        path = output / candidate
        if path.is_file():
            return path
    return None


def _build_passes(
    identity: bool,
    no_arithmetic: bool,
    no_constants: bool,
    no_strings: bool,
    no_junk: bool,
    no_control_flow: bool,
    no_split: bool,
    no_rename: bool,
    no_vm: bool = False,
    import_alias: bool = False,
    plugins: list[str] | None = None,
    deep_funcs: list[str] | None = None,
    strings_encrypt: bool = False,
) -> list[ObfuscationPass]:
    if identity:
        return [IdentityPass()]
    passes: list[ObfuscationPass] = []
    if import_alias:
        passes.append(ImportAliasPass())
    if not no_arithmetic:
        passes.append(ArithmeticPass())
    if not no_constants:
        passes.append(ConstantsPass())
    if not no_strings:
        passes.append(StringProtectPass(encrypt=strings_encrypt))
    if not no_junk:
        passes.append(JunkPass())
    if not no_control_flow:
        passes.append(ControlFlowPass())
    if not no_split:
        passes.append(SplitPass())
    if not no_rename:
        passes.append(RenamePass())
    if not no_vm:
        passes.append(VMPass())
    for name in plugins or []:
        passes.append(load_one(name))
    if deep_funcs:
        passes = [OptInPass(set(deep_funcs))] + passes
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
    no_arithmetic: bool = typer.Option(
        False,
        "--no-arithmetic",
        help="Disable arithmetic encoding.",
    ),
    no_constants: bool = typer.Option(
        False,
        "--no-constants",
        help="Disable constant protection.",
    ),
    no_strings: bool = typer.Option(
        False,
        "--no-strings",
        help="Disable string protection.",
    ),
    strings_encrypt: bool = typer.Option(
        False,
        "--strings-encrypt",
        help="AES-256-GCM seal string literals instead of base64 (key embedded inline).",
    ),
    no_junk: bool = typer.Option(
        False,
        "--no-junk",
        help="Disable junk code injection.",
    ),
    no_control_flow: bool = typer.Option(
        False,
        "--no-control-flow",
        help="Disable control-flow obfuscation.",
    ),
    no_split: bool = typer.Option(
        False,
        "--no-split",
        help="Disable function splitting.",
    ),
    no_rename: bool = typer.Option(
        False,
        "--no-rename",
        help="Disable name renaming.",
    ),
    no_vm: bool = typer.Option(
        False,
        "--no-vm",
        help="Disable bytecode VM compilation.",
    ),
    import_alias: bool = typer.Option(
        False,
        "--import-alias",
        help=(
            "Alias imported modules to high-entropy names so calls like "
            "``time.sleep`` lose their meaning."
        ),
    ),
    identity: bool = typer.Option(
        False,
        "--identity",
        help="Parse and re-emit without any transformation.",
    ),
    plugin: list[str] = typer.Option(
        [],
        "--plugin",
        help="Load an installed umbra.passes plugin by name (repeatable).",
    ),
    deep_funcs: list[str] = typer.Option(
        [],
        "--deep-funcs",
        help="Opt top-level function names into deep protection (repeatable).",
    ),
    embed_encrypted: bool = typer.Option(
        False,
        "--embed-encrypted",
        help="Seal non-entry modules with AEAD and ship an import-time loader.",
    ),
    onefile: bool = typer.Option(
        False,
        "--onefile",
        help="Emit a single self-contained runnable script (no manifest or loader files).",
    ),
    onefile_name: str = typer.Option(
        "",
        "--onefile-name",
        help="File name (without .py) for the one-file build; defaults to the source dir name.",
    ),
    pyinstaller_spec: Path | None = typer.Option(
        None,
        "--pyinstaller-spec",
        help=(
            "Write a PyInstaller spec for freezing the build to an executable "
            "(sealed .umbra blobs become bundled data)."
        ),
    ),
    key_file: Path | None = typer.Option(
        None,
        "--key",
        help="Reuse a 32-byte AES key file for a reproducible encrypted build.",
    ),
    key_env: str | None = typer.Option(
        None,
        "--key-env",
        help=(
            "Read a 32-byte AES key from an environment variable holding its "
            "64 hex characters; overrides --key."
        ),
    ),
    seed: int | None = typer.Option(
        None,
        "--seed",
        help="Seed for a reproducible build; same seed + same input yields identical output.",
    ),
    no_manifest: bool = typer.Option(
        False,
        "--no-manifest",
        help=(
            "Do not write umbra.manifest.json (it maps every renamed identifier "
            "back to its original, so release builds should ship without it)."
        ),
    ),
) -> None:
    """Protect a Python source tree."""
    if not source.is_dir():
        typer.echo(f"error: source is not a directory: {source}", err=True)
        raise typer.Exit(code=2)
    key: bytes | None
    if key_env is not None:
        key = _key_from_env(key_env)
    else:
        key = key_file.read_bytes() if key_file is not None else None
    reports = protect_path(
        source,
        output,
        _build_passes(
            identity,
            no_arithmetic,
            no_constants,
            no_strings,
            no_junk,
            no_control_flow,
            no_split,
            no_rename,
            no_vm,
            import_alias,
            plugin,
            deep_funcs,
            strings_encrypt,
        ),
        seed=seed,
    )
    output.mkdir(parents=True, exist_ok=True)
    entries = frozenset(
        str(report.output.relative_to(output)) for report in reports if report.is_entry
    )
    if onefile:
        build_onefile(
            output,
            name=onefile_name or source.name.strip("_ "),
            key=key,
            entries=entries,
            seed=seed,
        )
        typer.echo(f"wrote one-file build {source.name}.py to {output}")
        return
    manifest: dict[str, dict[str, str]] = {}
    for report in reports:
        rel = report.source.relative_to(source)
        manifest[str(rel)] = report.entries
        typer.echo(f"protected {rel}")
    if not no_manifest:
        (output / "umbra.manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
        )
    if embed_encrypted:
        sealed = build_encrypted(output, key, entries, seed=seed)
        entry_count = len(sealed.modules) - sealed.sealed_count
        typer.echo(f"sealed {sealed.sealed_count} module(s), kept {entry_count} entry point(s)")
    if pyinstaller_spec is not None:
        if not embed_encrypted:
            typer.echo(
                "error: --pyinstaller-spec requires --embed-encrypted (a sealed build)",
                err=True,
            )
            raise typer.Exit(code=2)
        entry = _pick_entry(output, entries)
        if entry is None:
            typer.echo("error: no entry module found for the PyInstaller spec", err=True)
            raise typer.Exit(code=2)
        write_pyinstaller_spec(
            output,
            entry,
            pyinstaller_spec,
            name=source.name.strip("_ "),
        )
        typer.echo(f"wrote PyInstaller spec to {pyinstaller_spec}")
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
    typer.echo(f"{len(findings)} finding(s) across {len(scans)} module(s)")


if __name__ == "__main__":
    app()
