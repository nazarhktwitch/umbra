"""Junk code injection.

Dead code behind an opaque always-false predicate is inserted at module level
and into every function body. The injected branch never executes, so behavior
is preserved, while the generated statements and the predicate both look like
real work. All injected identifiers are random natural-looking names.
"""

from __future__ import annotations

import ast

from core.transforms.base import (
    ObfuscationPass,
    TransformContext,
    insert_after_prelude,
    is_docstring,
)
from core.transforms.names import NameGenerator, collect_identifiers


def _binop(left: int, op: type[ast.operator], right: int) -> ast.BinOp:
    return ast.BinOp(
        left=ast.Constant(value=left),
        op=op(),
        right=ast.Constant(value=right),
    )


def _opaque_false(n: int) -> ast.Compare:
    """An always-false opaque predicate randomized per call site."""
    variant = n % 3
    if variant == 0:
        left = _binop(n, ast.Add, 1)
        right = ast.Constant(value=n)
        return ast.Compare(left=left, ops=[ast.Eq()], comparators=[right])
    if variant == 1:
        left = _binop(n, ast.Mult, 2)
        right = ast.Constant(value=n)
        return ast.Compare(left=left, ops=[ast.Eq()], comparators=[right])
    left = _binop(n, ast.Sub, 1)
    right = ast.Constant(value=n)
    return ast.Compare(left=left, ops=[ast.Eq()], comparators=[right])


def _junk_statements(names: NameGenerator, index: int) -> list[ast.stmt]:
    first = names.fresh_private()
    second = names.fresh_private()
    return [
        ast.Assign(
            targets=[ast.Name(id=first, ctx=ast.Store())],
            value=_binop(index % 1000, ast.Mod, 7),
        ),
        ast.Assign(
            targets=[ast.Name(id=second, ctx=ast.Store())],
            value=ast.BinOp(
                left=ast.Name(id=first, ctx=ast.Load()),
                op=ast.Add(),
                right=ast.Call(
                    func=ast.Name(id="abs", ctx=ast.Load()),
                    args=[ast.Constant(value=-3)],
                    keywords=[],
                ),
            ),
        ),
        ast.Expr(
            value=ast.Call(
                func=ast.Name(id="len", ctx=ast.Load()),
                args=[ast.Constant(value=names.fresh_phrase())],
                keywords=[],
            )
        ),
    ]


def _wrap_false(statements: list[ast.stmt], n: int) -> ast.stmt:
    return ast.If(
        test=_opaque_false(n),
        body=statements,
        orelse=[],
    )


class JunkPass(ObfuscationPass):
    """Insert dead code behind opaque always-false predicates.

    The injected code is unreachable and free of side effects, so the protected
    module behaves identically to the original.
    """

    name = "junk"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        counter = 0
        names = NameGenerator(collect_identifiers(module))

        def fresh() -> int:
            nonlocal counter
            counter += 1
            return counter

        for statement in list(module.body):
            if isinstance(
                statement, (ast.FunctionDef, ast.AsyncFunctionDef)
            ) and not statement.name.startswith("_"):
                body = statement.body
                start = 1 if body and is_docstring(body[0]) else 0
                statement.body = (
                    body[:start]
                    + [_wrap_false(_junk_statements(names, fresh()), fresh())]
                    + body[start:]
                )

        insert_after_prelude(module, [_wrap_false(_junk_statements(names, fresh()), fresh())])
        ast.fix_missing_locations(module)
