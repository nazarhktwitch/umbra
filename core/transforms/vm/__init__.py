"""VM pass: compile top-level functions to bytecode.

For every module-level function whose body the compiler can lower cleanly,
``VMPass`` replaces the ``def`` with an import-time call to
:func:`umbra_runtime.make_function` that binds the compiled body to the live
module namespace. The original ``def`` name is kept as the assignment target,
so every reference (including the renamed ``main`` entry) keeps working.
Functions that fail to compile are left untouched, which keeps the pass
differential-safe: the compiler raises :class:`UnsupportedConstruct` rather
than emitting wrong code.
"""

from __future__ import annotations

import ast
from typing import cast

from core.compiler import UnsupportedConstruct, compile_function
from core.ir import CodeObject
from core.transforms.base import ObfuscationPass, TransformContext, insert_after_prelude

_IMPORT_MODULE = "umbra_runtime"
_IMPORT_NAME = "make_function"
_ALIAS = "_umbra_vm_make"

_Scalar = str | bytes | int | float | bool | None


def _scalar(value: _Scalar) -> ast.expr:
    """Build an ``ast`` literal expression from a scalar Python value."""
    return ast.Constant(value)


def _tuple_of(values: tuple[_Scalar, ...]) -> ast.expr:
    """Build an ``ast.Tuple`` literal expression."""
    return ast.Tuple(elts=[_scalar(value) for value in values], ctx=ast.Load())


def _globals_call() -> ast.expr:
    return ast.Call(
        func=ast.Name(id="globals", ctx=ast.Load()),
        args=[],
        keywords=[],
    )


def _assign_location[T: ast.AST](node: T, lineno: int = 1, col_offset: int = 0) -> T:
    for child in ast.walk(node):
        if isinstance(child, (ast.expr, ast.stmt)):
            child.lineno = lineno
            child.col_offset = col_offset
            child.end_lineno = lineno
            child.end_col_offset = col_offset + 1
    return node


def _assignment_for(name: str, code: CodeObject, alias: str) -> ast.stmt:
    value = ast.Call(
        func=ast.Name(id=alias, ctx=ast.Load()),
        args=[
            _scalar(code.name),
            _tuple_of(code.argnames),
            _scalar(code.vararg),
            _scalar(code.kwarg),
            _tuple_of(cast(tuple[_Scalar, ...], code.consts)),
            _tuple_of(code.names),
            _scalar(code.bytecode),
            _scalar(code.local_count),
            _globals_call(),
        ],
        keywords=[],
    )
    return _assign_location(ast.Assign(targets=[ast.Name(id=name, ctx=ast.Store())], value=value))


def _import_statement(alias: str) -> ast.stmt:
    return _assign_location(
        ast.ImportFrom(
            module=_IMPORT_MODULE,
            names=[ast.alias(name=_IMPORT_NAME, asname=alias)],
            level=0,
        )
    )


def _free_alias(module: ast.Module) -> str:
    used = {node.id for node in ast.walk(module) if isinstance(node, ast.Name)}
    used.update(node.arg for node in ast.walk(module) if isinstance(node, ast.arg))
    alias = _ALIAS
    counter = 0
    while alias in used:
        alias = f"{_ALIAS}_{counter}"
        counter += 1
    return alias


class VMPass(ObfuscationPass):
    """Compile top-level functions into :class:`~core.ir.Function` objects."""

    name = "vm"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        compiled: list[tuple[ast.FunctionDef, CodeObject]] = []
        for statement in module.body:
            if not isinstance(statement, ast.FunctionDef):
                continue
            try:
                code = compile_function(statement)
            except UnsupportedConstruct as exc:
                context.warn(f"{statement.name}: vm skipped - {exc}")
                continue
            compiled.append((statement, code))
            context.warn(f"{statement.name}: compiled to VM bytecode")
        if not compiled:
            return
        alias = _free_alias(module)
        for statement, code in compiled:
            index = module.body.index(statement)
            module.body[index] = _assignment_for(statement.name, code, alias)
        insert_after_prelude(module, [_import_statement(alias)])
