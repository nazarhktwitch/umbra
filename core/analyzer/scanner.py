"""Scan modules for constructs that resist static protection.

The scanner walks a module's AST and emits one finding per risky construct.
A finding is a (kind, location, detail) triple that the CLI can render in a
one-line-per-finding format. Findings do not block protection; they are a
heads-up for the user about code that may misbehave after transforms.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

from core.pipeline import iter_python_files

_CODE_EVAL = frozenset({"eval", "exec", "compile"})
_INTROSPECT = frozenset({"globals", "locals", "vars", "__import__", "dir"})
_REFLECT_ATTRS = frozenset(
    {
        "__code__",
        "__func__",
        "__globals__",
        "__qualname__",
        "__module__",
    }
)


@dataclass(frozen=True)
class Finding:
    """One risky construct found in a module."""

    kind: str
    line: int
    detail: str


@dataclass
class FileScan:
    """Scan result for a single module."""

    source: Path
    findings: list[Finding] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return not self.findings

    def by_line(self, line: int) -> list[Finding]:
        return [f for f in self.findings if f.line == line]


def _find_call_names(node: ast.AST) -> list[tuple[str, int]]:
    calls: list[tuple[str, int]] = []
    for sub in ast.walk(node):
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Name)
            and sub.func.id in _CODE_EVAL
        ):
            calls.append((sub.func.id, sub.lineno))
    return calls


def _find_reflect_attrs(node: ast.AST) -> list[tuple[str, int]]:
    attrs: list[tuple[str, int]] = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Attribute) and sub.attr in _REFLECT_ATTRS:
            attrs.append((sub.attr, sub.lineno))
    return attrs


def _find_introspect_calls(node: ast.AST) -> list[tuple[str, int]]:
    calls: list[tuple[str, int]] = []
    for sub in ast.walk(node):
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Name)
            and sub.func.id in _INTROSPECT
        ):
            calls.append((sub.func.id, sub.lineno))
    return calls


def _find_inspect_getsource(node: ast.AST) -> list[tuple[str, int]]:
    calls: list[tuple[str, int]] = []
    for sub in ast.walk(node):
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Attribute)
            and sub.func.attr == "getsource"
            and isinstance(sub.func.value, ast.Name)
            and sub.func.value.id == "inspect"
        ):
            calls.append(("inspect.getsource", sub.lineno))
    return calls


def _find_pickle(node: ast.AST) -> list[tuple[str, int]]:
    calls: list[tuple[str, int]] = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
            name = f"{getattr(sub.func.value, 'id', '')}.{sub.func.attr}"
            if name in (
                "pickle.dumps",
                "pickle.loads",
                "pickle.dump",
                "pickle.load",
                "marshal.dumps",
                "marshal.loads",
            ):
                calls.append((name, sub.lineno))
    return calls


def _find_monkeypatch(node: ast.AST) -> list[tuple[str, int]]:
    findings: list[tuple[str, int]] = []
    for sub in ast.walk(node):
        if (
            isinstance(sub, ast.Attribute)
            and isinstance(sub.ctx, ast.Store)
            and sub.attr.startswith("__")
            and sub.attr.endswith("__")
        ):
            findings.append((f"assign dunder {sub.attr}", sub.lineno))
    return findings


def scan_module(tree: ast.Module) -> list[Finding]:
    """Scan a parsed module for protection-relevant constructs."""
    findings: list[Finding] = []
    findings.extend(
        Finding(kind="code-eval", line=line, detail=f"dynamic code: {name}")
        for name, line in _find_call_names(tree)
    )
    findings.extend(
        Finding(kind="introspection", line=line, detail=f"introspection call: {name}")
        for name, line in _find_introspect_calls(tree)
    )
    findings.extend(
        Finding(kind="code-eval", line=line, detail=f"reflects on runtime attrs: {attr}")
        for attr, line in _find_reflect_attrs(tree)
    )
    findings.extend(
        Finding(kind="code-eval", line=line, detail=f"source inspection: {name}")
        for name, line in _find_inspect_getsource(tree)
    )
    findings.extend(
        Finding(kind="serialization", line=line, detail=f"binary serialization: {name}")
        for name, line in _find_pickle(tree)
    )
    findings.extend(
        Finding(kind="monkeypatch", line=line, detail=f"mutates dunder attribute: {name}")
        for name, line in _find_monkeypatch(tree)
    )
    return findings


def scan_path(source: Path) -> list[FileScan]:
    """Scan every ``*.py`` file under ``source``."""
    scans: list[FileScan] = []
    for path in iter_python_files(source):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        scans.append(FileScan(source=path, findings=scan_module(tree)))
    return scans
