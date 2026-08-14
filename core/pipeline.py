"""Protection pipeline: collect sources, run passes, emit a protected build."""

from __future__ import annotations

import ast
import random
import shutil
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from core.parser import has_entry_guard
from core.transforms.base import ObfuscationPass, TransformContext
from core.transforms.rename.guards import collect_reference_guards

_IGNORED_DIRS = frozenset(
    {
        "__pycache__",
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        ".eggs",
    }
)


@dataclass
class ModuleReport:
    """Result of protecting a single module."""

    source: Path
    output: Path
    passes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    entries: dict[str, str] = field(default_factory=dict)
    is_entry: bool = False


def _is_ignored(path: Path, root: Path) -> bool:
    rel = path.relative_to(root)
    return any(part in _IGNORED_DIRS for part in rel.parts)


def iter_python_files(root: Path) -> Iterable[Path]:
    """Yield ``*.py`` files under ``root``, skipping ignored directories."""
    for path in sorted(root.rglob("*.py")):
        if not _is_ignored(path, root):
            yield path


def _unparse_module(tree: ast.Module) -> str:
    text = ast.unparse(tree)
    if not text.endswith("\n"):
        text += "\n"
    return text


def _protect_module(
    src: Path,
    dest: Path,
    passes: Sequence[ObfuscationPass],
    reserved: set[str],
    seed: int | None = None,
) -> ModuleReport:
    source = src.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(src))
    context = TransformContext(module_path=src, reserved=reserved, seed=seed)
    applied: list[str] = []
    for transform in passes:
        applied.append(transform.name)
        transform.transform(tree, context)
    dest.write_text(_unparse_module(tree), encoding="utf-8")
    return ModuleReport(
        source=src,
        output=dest,
        passes=applied,
        warnings=list(context.warnings),
        entries=dict(context.entries),
        is_entry=has_entry_guard(source),
    )


def protect_path(
    src: Path,
    out: Path,
    passes: Sequence[ObfuscationPass],
    seed: int | None = None,
) -> tuple[ModuleReport, ...]:
    """Protect every file under ``src`` into ``out``.

    ``.py`` files go through the pass pipeline; every other file is copied
    verbatim. Returns one report per protected module. Pass ``seed`` to make
    the build reproducible (and to vary between seeds) by seeding the global
    ``random`` stream used by the transforms.
    """
    if not src.is_dir():
        raise ValueError(f"source is not a directory: {src}")
    if seed is not None:
        random.seed(seed)
    reports: list[ModuleReport] = []
    guards = collect_reference_guards(src)
    for path in sorted(src.rglob("*")):
        if _is_ignored(path, src):
            continue
        rel = path.relative_to(src)
        dest = out / rel
        if path.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".py":
            reports.append(_protect_module(path, dest, passes, guards.get(path, set()), seed=seed))
        else:
            shutil.copy2(path, dest)
    return tuple(reports)
