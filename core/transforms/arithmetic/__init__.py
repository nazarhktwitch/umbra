"""Arithmetic encoding of integer literals.

Every ``int`` constant (outside annotations, match patterns, booleans, slice
positions, and huge literals) is replaced with an expression that evaluates to
the same value: ``42 -> (24 + 18)`` or ``42 -> ((3 * 14) + 0)``. The encoding is
exact for arbitrary integers, uses no runtime calls, and is recursively applied
until the leaves are small enough to stop. A module-level helper wraps the
resulting expression so its value stays intact after the constants pass.
"""

from __future__ import annotations

import ast
import random
from typing import cast

from core.transforms.base import ObfuscationPass, TransformContext

_DEPTH = 2
_STOP = 999

_INT_OPERATORS: tuple[type[ast.operator], ...] = (
    ast.Add,
    ast.Sub,
    ast.Add,
    ast.Add,
    ast.Mult,
)


def _decompose(value: int, depth: int) -> ast.expr:
    """Build an arithmetic expression that equals ``value`` exactly."""
    if depth <= 0 or abs(value) <= _STOP:
        return ast.Constant(value=value)
    op = random.choice(_INT_OPERATORS)
    if op is ast.Mult:
        divisor = random.randint(2, 9)
        quotient = value // divisor
        remainder = value - divisor * quotient
        left: ast.expr = ast.BinOp(
            left=ast.Constant(value=divisor),
            op=ast.Mult(),
            right=_decompose(quotient, depth - 1),
        )
        return ast.BinOp(left=left, op=ast.Add(), right=_decompose(remainder, depth - 1))
    if op is ast.Add:
        split = value // 2
        left = _decompose(split, depth - 1)
        right = _decompose(value - split, depth - 1)
        return ast.BinOp(left=left, op=ast.Add(), right=right)
    split = random.randint(0, abs(value))
    left = _decompose(value + split, depth - 1)
    right = _decompose(split, depth - 1)
    return ast.BinOp(left=left, op=ast.Sub(), right=right)


def _is_number(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, int)
        and not isinstance(node.value, bool)
    )


def _collected_numbers(tree: ast.AST) -> set[ast.Constant]:
    """Return integer constants that must stay literal."""
    kept: set[ast.Constant] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Slice):
            for expr in (node.lower, node.upper, node.step):
                if expr is not None and _is_number(expr):
                    kept.add(expr)  # type: ignore[arg-type]
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, int)
            and not isinstance(node.slice.value, bool)
        ):
            kept.add(node.slice)
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, int)
            and abs(node.value) > 10**18
        ):
            kept.add(node)
    return kept


class _ArithmeticRewriter(ast.NodeTransformer):
    """Rewrites integer literals into exact arithmetic expressions."""

    def __init__(self, kept: set[ast.Constant]) -> None:
        self.kept = kept
        self._in_annotation = 0
        self._slice_depth = 0

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if not _is_number(node) or self._in_annotation or self._slice_depth or node in self.kept:
            return node
        return _decompose(cast(int, node.value), _DEPTH)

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


class ArithmeticPass(ObfuscationPass):
    """Hide integer literals behind exact arithmetic expressions.

    Docstrings, type annotations, booleans, match patterns, slice positions,
    and literals too large to encode compactly are left untouched. The encoded
    value is always recomputed to the exact original integer.
    """

    name = "arithmetic"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        kept = _collected_numbers(module)
        _ArithmeticRewriter(kept).visit(module)
        ast.fix_missing_locations(module)
