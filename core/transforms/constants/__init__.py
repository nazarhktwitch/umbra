"""Hide numeric literals by rewriting them as runtime-computed values.

Every ``int`` and ``float`` constant (outside annotations, match patterns,
boolean literals, and slice positions) is replaced with an expression that
produces the same value at runtime: ``42 -> dec("NDI=")``.  Two small decoders
are emitted once per module with random, natural-looking names, mirroring the
string-protection pass.
"""

from __future__ import annotations

import ast
import base64
from typing import cast

from core.transforms.base import ObfuscationPass, TransformContext, insert_after_prelude
from core.transforms.names import NameGenerator, collect_identifiers

_INT_HELPER_BODY = (
    "def {name}(payload):\n"
    "    import base64\n"
    "    return int(base64.b64decode(payload).decode('ascii'))\n"
)
_FLOAT_HELPER_BODY = (
    "def {name}(payload):\n"
    "    import base64\n"
    "    return float(base64.b64decode(payload).decode('ascii'))\n"
)


def _encode_int(value: int) -> str:
    return base64.b64encode(repr(value).encode("ascii")).decode("ascii")


def _encode_float(value: float) -> str:
    return base64.b64encode(repr(value).encode("ascii")).decode("ascii")


def _protect(node: ast.Constant, int_helper: str, float_helper: str) -> ast.Call:
    if isinstance(node.value, float):
        return ast.Call(
            func=ast.Name(id=float_helper, ctx=ast.Load()),
            args=[ast.Constant(value=_encode_float(node.value))],
            keywords=[],
        )
    return ast.Call(
        func=ast.Name(id=int_helper, ctx=ast.Load()),
        args=[ast.Constant(value=_encode_int(cast(int, node.value)))],
        keywords=[],
    )


def _is_number(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float))
        and not isinstance(node.value, bool)
    )


def _collected_numbers(tree: ast.AST) -> set[ast.Constant]:
    """Return numeric constants that must stay literal (slice positions)."""
    kept: set[ast.Constant] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Slice):
            for expr in (node.lower, node.upper, node.step):
                if expr is not None and _is_number(expr):
                    kept.add(expr)  # type: ignore[arg-type]
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, (int, float))
            and not isinstance(node.slice.value, bool)
        ):
            kept.add(node.slice)
    return kept


class _ConstantRewriter(ast.NodeTransformer):
    """Rewrites numeric constants into decoder calls, with exclusions."""

    def __init__(self, kept: set[ast.Constant], int_helper: str, float_helper: str) -> None:
        self.kept = kept
        self.int_helper = int_helper
        self.float_helper = float_helper
        self._in_annotation = 0
        self._slice_depth = 0

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if not _is_number(node) or self._in_annotation or self._slice_depth or node in self.kept:
            return node
        return _protect(node, self.int_helper, self.float_helper)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST:
        self.generic_visit(node.target)
        if node.value is not None:
            self.generic_visit(node.value)
        self._in_annotation += 1
        try:
            self.generic_visit(node.annotation)
        finally:
            self._in_annotation -= 1
        return node

    def visit_arg(self, node: ast.arg) -> ast.AST:
        if node.annotation is not None:
            self._in_annotation += 1
            try:
                self.visit(node.annotation)
            finally:
                self._in_annotation -= 1
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        for decorator in node.decorator_list:
            self.visit(decorator)
        self.generic_visit(node.args)
        if node.returns is not None:
            self._in_annotation += 1
            try:
                self.visit(node.returns)
            finally:
                self._in_annotation -= 1
        for statement in node.body:
            self.visit(statement)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        for decorator in node.decorator_list:
            self.visit(decorator)
        self.generic_visit(node.args)
        if node.returns is not None:
            self._in_annotation += 1
            try:
                self.visit(node.returns)
            finally:
                self._in_annotation -= 1
        for statement in node.body:
            self.visit(statement)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        for decorator in node.decorator_list:
            self.visit(decorator)
        for base in node.bases:
            self.visit(base)
        for keyword in node.keywords:
            self.visit(keyword.value)
        for statement in node.body:
            self.visit(statement)
        return node

    def visit_Slice(self, node: ast.Slice) -> ast.AST:
        self._slice_depth += 1
        try:
            return self.generic_visit(node)
        finally:
            self._slice_depth -= 1

    def visit_MatchValue(self, node: ast.MatchValue) -> ast.AST:
        return node

    def visit_MatchAs(self, node: ast.MatchAs) -> ast.AST:
        if node.pattern is not None:
            self.visit(node.pattern)
        return node

    def visit_MatchMapping(self, node: ast.MatchMapping) -> ast.AST:
        for value in node.patterns:
            self.visit(value)
        return node

    def visit_MatchClass(self, node: ast.MatchClass) -> ast.AST:
        for sub in node.patterns:
            self.visit(sub)
        for sub in node.kwd_patterns:
            self.visit(sub)
        return node

    def visit_MatchStar(self, node: ast.MatchStar) -> ast.AST:
        return node

    def visit_MatchSequence(self, node: ast.MatchSequence) -> ast.AST:
        for sub in node.patterns:
            self.visit(sub)
        return node

    def visit_MatchOr(self, node: ast.MatchOr) -> ast.AST:
        for sub in node.patterns:
            self.visit(sub)
        return node


class ConstantsPass(ObfuscationPass):
    """Hide numeric literals behind runtime decoders.

    Docstrings, type annotations, boolean literals, match patterns, and slice
    positions are deliberately left untouched so the module behaves exactly
    like the original.
    """

    name = "constants"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        kept = _collected_numbers(module)
        names = NameGenerator(collect_identifiers(module))
        int_helper = names.fresh()
        float_helper = names.fresh()
        _ConstantRewriter(kept, int_helper, float_helper).visit(module)
        helpers = ast.parse(
            _INT_HELPER_BODY.format(name=int_helper)
            + "\n"
            + _FLOAT_HELPER_BODY.format(name=float_helper)
        ).body
        insert_after_prelude(module, helpers)
        ast.fix_missing_locations(module)
