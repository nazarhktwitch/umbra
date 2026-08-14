"""Base classes and shared context for obfuscation passes."""

from __future__ import annotations

import ast
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path


def is_docstring(statement: ast.stmt) -> bool:
    """True if ``statement`` is a string-literal expression (a docstring)."""
    return (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and isinstance(statement.value.value, str)
    )


def insert_after_prelude(module: ast.Module, statements: list[ast.stmt]) -> None:
    """Insert ``statements`` after the docstring and ``__future__`` imports."""
    index = 0
    if module.body and is_docstring(module.body[0]):
        index = 1
    while index < len(module.body):
        statement = module.body[index]
        if not isinstance(statement, ast.ImportFrom) or statement.module != "__future__":
            break
        index += 1
    module.body[index:index] = statements


@dataclass
class TransformContext:
    """Per-module context passed through the pass pipeline."""

    module_path: Path
    warnings: list[str] = field(default_factory=list)
    reserved: set[str] = field(default_factory=set)
    entries: dict[str, str] = field(default_factory=dict)
    deep_funcs: set[str] = field(default_factory=set)
    seed: int | None = None

    def warn(self, message: str) -> None:
        """Record a non-fatal warning (e.g. graceful degradation of a function)."""
        self.warnings.append(message)


class ObfuscationPass(ABC):
    """A single, independently-testable transformation over an ``ast.Module``.

    Passes mutate the module tree in place. A pass that is not differential-safe
    on the golden corpus must not be enabled by default in any profile.
    """

    name: str

    @abstractmethod
    def transform(self, module: ast.Module, context: TransformContext) -> None:
        """Apply the transformation to ``module`` in place."""
        raise NotImplementedError
