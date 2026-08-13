"""Whole-tree import guards for module-level renaming.

Module-level names can be referenced from other modules in the same project
(``from pkg.mod import helper`` or ``import pkg.mod; pkg.mod.helper()``).  When
the renamer turns module-level functions and classes into gibberish, those
references would break.  This module scans the whole source tree first and
computes, for every file, the set of module-level names that other files use,
so the renamer can keep them untouched.
"""

from __future__ import annotations

import ast
from pathlib import Path


class _ModuleKeyError(LookupError):
    pass


def _resolve(name: str, root: Path) -> Path:
    """Resolve a dotted module name to a source file under ``root``."""
    parts = name.split(".")
    folder = root
    rest = list(parts)
    while rest:
        head = rest.pop(0)
        pkg = folder / head / "__init__.py"
        mod = folder / f"{head}.py"
        if pkg.exists():
            if not rest:
                return pkg
            folder = folder / head
            continue
        if mod.exists():
            if rest:
                raise _ModuleKeyError(name)
            return mod
        raise _ModuleKeyError(name)
    raise _ModuleKeyError(name)


def _dotted_chain(node: ast.AST) -> str | None:
    """Return the dotted name ``a.b.c`` for a pure attribute/name chain."""
    if not isinstance(node, ast.expr):
        return None
    parts: list[str] = []
    current: ast.expr = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
    else:
        return None
    return ".".join(reversed(parts))


def _file_exports(path: Path) -> set[str]:
    """Module-level binding names of a file."""
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        return set()
    exported: set[str] = set()
    for statement in tree.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            exported.add(statement.name)
        elif isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name):
                    exported.add(target.id)
        elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
            exported.add(statement.target.id)
    return exported


def _module_candidates(path: Path, root: Path) -> list[str]:
    """Possible dotted module names for ``path`` under ``root``."""
    rel = path.relative_to(root)
    parts = list(rel.with_suffix("").parts)
    names: list[str] = []
    if parts[-1] == "__init__":
        names.append(".".join(parts[:-1]) if len(parts) > 1 else "")
    else:
        names.append(".".join(parts))
    return [name for name in names if name]


def _relative_base(path: Path, root: Path, level: int, module: str) -> str:
    pkg: list[str] = []
    current: Path | None = path.parent
    while current is not None and current != root and current.parent != current:
        if not (current / "__init__.py").exists():
            break
        pkg.insert(0, current.name)
        current = current.parent
    for _ in range(level):
        if pkg:
            pkg.pop()
    base = ".".join(pkg)
    return f"{base}.{module}" if base and module else module


def collect_reference_guards(root: Path) -> dict[Path, set[str]]:
    """Map each source file to the module-level names other files rely on.

    Guards cover ``from pkg.mod import name``, ``import pkg.mod`` followed by
    ``pkg.mod.attr`` chains, and ``from pkg.mod import *`` (which forces every
    module-level name to stay).
    """
    files = sorted(root.rglob("*.py"))
    paths_by_name: dict[str, Path] = {}
    for path in files:
        for dotted in _module_candidates(path, root):
            paths_by_name[dotted] = path
    guards: dict[Path, set[str]] = {path: set() for path in files}

    for path in files:
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:
            continue

        imports_here: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports_here.extend(alias.name for alias in node.names)
                continue
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.level:
                base = _relative_base(path, root, node.level, node.module or "")
            else:
                base = node.module or ""
            for alias in node.names:
                if alias.name == "*":
                    target = paths_by_name.get(base)
                    if target is not None:
                        guards.setdefault(target, set()).update(_file_exports(target))
                    continue
                try:
                    target = _resolve(f"{base}.{alias.name}", root)
                except _ModuleKeyError:
                    continue
                guards.setdefault(target, set()).add(alias.name)

        for dotted in imports_here:
            try:
                target = _resolve(dotted, root)
            except _ModuleKeyError:
                continue
            prefix = dotted
            for sub in ast.walk(tree):
                chain = _dotted_chain(sub)
                if not chain or chain == prefix or not chain.startswith(prefix + "."):
                    continue
                head = chain[len(prefix) + 1 :].split(".")[0]
                if head:
                    guards.setdefault(target, set()).add(head)
    return guards
