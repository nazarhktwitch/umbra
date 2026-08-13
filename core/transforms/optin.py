"""Per-function opt-in for deep protection.

A function is selected for deep protection either because its name appears in
an explicit configuration (``--deep-funcs``) or because it carries the marker
decorator ``@umbra.deep`` in the source. Selection is recorded on the
:class:`~core.transforms.base.TransformContext` so later passes (control-flow,
the VM pass, rename) can apply or relax per-function transforms, and the marker
is stripped from the emitted module so the protected output does not need the
marker symbol at runtime.
"""

from __future__ import annotations

import ast

from core.transforms.base import ObfuscationPass, TransformContext


def _decorator_name(decorator: ast.expr) -> str | None:
    """Return the dotted name of a decorator, or None for non-name decorators."""
    parts: list[str] = []
    current = decorator
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
    else:
        return None
    return ".".join(reversed(parts))


def collect_opt_in(module: ast.Module, configured: set[str]) -> set[str]:
    """Return the names of functions selected for deep protection.

    Selection is the union of the ``configured`` set and any top-level
    ``@umbra.deep``-marked function, limited to functions that actually exist
    in the module. Nested/local functions are selected when their enclosing
    function is selected.
    """
    selected: set[str] = set()
    for statement in module.body:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
            statement.name in configured
            or any(_decorator_name(d) == "umbra.deep" for d in statement.decorator_list)
        ):
            selected.add(statement.name)
    return selected


def strip_markers(module: ast.Module) -> None:
    """Remove every ``@umbra.deep`` decorator so the output runs standalone."""
    for statement in ast.walk(module):
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            statement.decorator_list = [
                d for d in statement.decorator_list if _decorator_name(d) != "umbra.deep"
            ]


class OptInPass(ObfuscationPass):
    """Resolve per-function opt-in markers and propagate them on context."""

    name = "opt_in"

    def __init__(self, deep_funcs: set[str] | None = None) -> None:
        self.deep_funcs = deep_funcs or set()

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        selected = collect_opt_in(module, self.deep_funcs)
        context.deep_funcs.update(selected)
        strip_markers(module)
        for name in selected:
            context.warn(f"{name}: selected for deep protection")
