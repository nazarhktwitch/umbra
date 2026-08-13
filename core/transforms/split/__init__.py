"""Function splitting via a dispatch loop.

Long function bodies are split into consecutive chunks that execute one after
another from a step counter, so the original straight-line body becomes a set
of ``if step == k`` arms inside a single loop. Chunks never cross statement
boundaries and never reorder statements, so the function behaves exactly like
the original.
"""

from __future__ import annotations

import ast

from core.transforms.base import ObfuscationPass, TransformContext, is_docstring
from core.transforms.names import NameGenerator, collect_identifiers

_MIN_STATEMENTS = 3
_CHUNK_SIZE = 2


def _chunks(statements: list[ast.stmt]) -> list[list[ast.stmt]]:
    return [
        statements[index : index + _CHUNK_SIZE] for index in range(0, len(statements), _CHUNK_SIZE)
    ]


def _dispatch_loop(
    step: str,
    chunks: list[list[ast.stmt]],
) -> ast.stmt:
    arms: list[ast.stmt] = [
        ast.If(
            test=ast.Compare(
                left=ast.Name(id=step, ctx=ast.Load()),
                ops=[ast.Eq()],
                comparators=[ast.Constant(value=index)],
            ),
            body=chunk,
            orelse=[],
        )
        for index, chunk in enumerate(chunks)
    ]
    arms.append(
        ast.AugAssign(
            target=ast.Name(id=step, ctx=ast.Store()),
            op=ast.Add(),
            value=ast.Constant(value=1),
        )
    )
    return ast.While(
        test=ast.Compare(
            left=ast.Name(id=step, ctx=ast.Load()),
            ops=[ast.Lt()],
            comparators=[ast.Constant(value=len(chunks))],
        ),
        body=arms,
        orelse=[],
    )


class SplitPass(ObfuscationPass):
    """Split long function bodies into a step-dispatch loop.

    Only straight-line statement lists are split; the injected step variable
    starts with an underscore (untouched by name renaming) and never collides
    with an existing name in the module.
    """

    name = "split"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        names = NameGenerator(collect_identifiers(module))
        for node in ast.walk(module):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            start = 1 if node.body and is_docstring(node.body[0]) else 0
            statements = node.body[start:]
            if len(statements) < _MIN_STATEMENTS:
                continue
            step = names.fresh_private()
            node.body = node.body[:start] + [
                ast.Assign(
                    targets=[ast.Name(id=step, ctx=ast.Store())],
                    value=ast.Constant(value=0),
                ),
                _dispatch_loop(step, _chunks(statements)),
            ]
        ast.fix_missing_locations(module)
