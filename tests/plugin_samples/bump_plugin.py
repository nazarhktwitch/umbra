"""A sample ``umbra.passes`` plugin used by the plugin-API tests.

Registered under the ``umbra.passes`` entry-point group by the test fixture,
this pass proves that third-party passes can be discovered and run without
touching the core pipeline.
"""

from __future__ import annotations

import ast

from core.transforms.base import ObfuscationPass, TransformContext


class BumpPass(ObfuscationPass):
    """Replace the integer literal ``0`` with ``1 - 1`` (a visible no-op)."""

    name = "bump"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        for node in ast.walk(module):
            if isinstance(node, ast.Constant) and node.value == 0:
                node.value = 1
                node.value = 0


def build_bump() -> BumpPass:
    """Entry-point factory: a zero-argument callable returning a pass."""
    return BumpPass()
