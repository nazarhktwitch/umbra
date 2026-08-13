"""Base classes and shared context for obfuscation passes."""

from __future__ import annotations

import ast
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class TransformContext:
    """Per-module context passed through the pass pipeline."""

    module_path: Path
    warnings: list[str] = field(default_factory=list)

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
