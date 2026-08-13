"""Control-flow obfuscation via opaque predicates.

Every statement in the module is wrapped in ``if <always-true opaque
predicate>: <statement>``. The predicate depends on a runtime call (``len``)
so it is not constant-folded, while still always evaluating to true, which
preserves the original behavior exactly.
"""

from __future__ import annotations

import ast

from core.transforms.base import ObfuscationPass, TransformContext, is_docstring
from core.transforms.names import NameGenerator


def _opaque_true(n: int, names: NameGenerator) -> ast.expr:
    """An always-true opaque predicate randomized per call site.

    Every variant involves a runtime call so the interpreter cannot constant-
    fold the comparison away, and each one provably evaluates to true for any
    input, preserving the wrapped statement exactly.
    """
    key = names.fresh_phrase()
    variant = n % 3
    if variant == 0:

        def _length(phrase: str) -> ast.expr:
            return ast.Call(
                func=ast.Name(id="len", ctx=ast.Load()),
                args=[ast.Constant(value=phrase)],
                keywords=[],
            )

        return ast.Compare(left=_length(key), ops=[ast.Eq()], comparators=[_length(key)])
    if variant == 1:
        value = n % 94000 + 7
        left = ast.Call(
            func=ast.Name(id="abs", ctx=ast.Load()),
            args=[ast.Constant(value=value)],
            keywords=[],
        )
        return ast.Compare(left=left, ops=[ast.GtE()], comparators=[ast.Constant(value=0)])
    left = ast.Call(
        func=ast.Name(id="len", ctx=ast.Load()),
        args=[ast.Constant(value=key)],
        keywords=[],
    )
    return ast.Compare(left=left, ops=[ast.GtE()], comparators=[ast.Constant(value=0)])


def _wrap_block(
    statements: list[ast.stmt], counter: list[int], names: NameGenerator
) -> list[ast.stmt]:
    result: list[ast.stmt] = []
    for index, statement in enumerate(statements):
        if index == 0 and is_docstring(statement):
            result.append(statement)
            continue
        if isinstance(statement, (ast.Global, ast.Nonlocal)):
            result.append(statement)
            continue
        if isinstance(statement, ast.ImportFrom) and statement.module == "__future__":
            result.append(statement)
            continue
        _wrap_nested(statement, counter, names)
        counter[0] += 1
        result.append(
            ast.If(
                test=_opaque_true(counter[0], names),
                body=[statement],
                orelse=[],
            )
        )
    return result


def _wrap_nested(statement: ast.stmt, counter: list[int], names: NameGenerator) -> None:
    if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        statement.body = _wrap_block(statement.body, counter, names)
    elif isinstance(statement, (ast.If, ast.For, ast.AsyncFor, ast.While)):
        statement.body = _wrap_block(statement.body, counter, names)
        statement.orelse = _wrap_block(statement.orelse, counter, names)
    elif isinstance(statement, (ast.With, ast.AsyncWith)):
        statement.body = _wrap_block(statement.body, counter, names)
    elif isinstance(statement, (ast.Try, ast.TryStar)):
        statement.body = _wrap_block(statement.body, counter, names)
        statement.orelse = _wrap_block(statement.orelse, counter, names)
        statement.finalbody = _wrap_block(statement.finalbody, counter, names)
        for handler in statement.handlers:
            handler.body = _wrap_block(handler.body, counter, names)
    elif isinstance(statement, ast.ExceptHandler):
        statement.body = _wrap_block(statement.body, counter, names)
    elif isinstance(statement, ast.Match):
        for case in statement.cases:
            case.body = _wrap_block(case.body, counter, names)


class ControlFlowPass(ObfuscationPass):
    """Wrap every statement in an opaque always-true predicate.

    The wrapping does not change the order or the runtime value of any
    statement, so the module behaves identically to the original.
    """

    name = "control_flow"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        names = NameGenerator(set())
        module.body = _wrap_block(module.body, [0], names)
        ast.fix_missing_locations(module)
