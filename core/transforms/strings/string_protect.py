"""Replace string literals with calls to a runtime decoder.

The decoder is emitted once per module and expands every protected literal
from a base64 payload. Only plain string constants are rewritten; docstrings,
annotations, pattern constants, and f-string parts are left intact so that
the protected module behaves exactly like the original.
"""

from __future__ import annotations

import ast
import base64

from core.transforms.base import ObfuscationPass, TransformContext
from core.transforms.names import NameGenerator, collect_identifiers

_HELPER_BODY = (
    "def {name}(payload):\n"
    "    import base64\n"
    "    return base64.b64decode(payload.encode('utf-8')).decode('utf-8')\n"
)


def _encode(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def _is_plain_string(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


class _StringRewriter(ast.NodeTransformer):
    """Rewrites plain string constants into decoder calls."""

    def __init__(self, helper_name: str) -> None:
        self.helper_name = helper_name
        self._in_annotation = 0
        self._skip = False

    def _protect(self, value: str) -> ast.Call:
        return ast.Call(
            func=ast.Name(id=self.helper_name, ctx=ast.Load()),
            args=[ast.Constant(value=_encode(value))],
            keywords=[],
        )

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        value = node.value
        if isinstance(value, str) and not self._in_annotation and not self._skip:
            return self._protect(value)
        return node

    def visit_Expr(self, node: ast.Expr) -> ast.AST:
        docstring = (
            isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
            and self._in_annotation == 0
        )
        self._skip = docstring
        try:
            return self.generic_visit(node)
        finally:
            self._skip = False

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

    def visit_JoinedStr(self, node: ast.JoinedStr) -> ast.AST:
        for value in node.values:
            if isinstance(value, ast.FormattedValue):
                self.visit(value)
        return node


def _is_docstring_statement(node: ast.stmt) -> bool:
    return isinstance(node, ast.Expr) and _is_plain_string(node.value)


def _is_future_import(node: ast.stmt) -> bool:
    return isinstance(node, ast.ImportFrom) and node.module == "__future__"


def _insert_after_prelude(module: ast.Module, helper: list[ast.stmt]) -> None:
    """Insert the helper after the module docstring and future imports."""
    index = 0
    if module.body and _is_docstring_statement(module.body[0]):
        index = 1
    while index < len(module.body) and _is_future_import(module.body[index]):
        index += 1
    module.body[index:index] = helper


class StringProtectPass(ObfuscationPass):
    """Hide string literals behind a runtime decoder.

    Docstrings, type annotations, and constants used inside match patterns
    are deliberately left untouched, as are f-string fragments.
    """

    name = "strings"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        helper_name = NameGenerator(collect_identifiers(module)).fresh()
        rewriter = _StringRewriter(helper_name)
        rewriter.visit(module)
        helper = ast.parse(_HELPER_BODY.format(name=helper_name)).body
        _insert_after_prelude(module, helper)
        ast.fix_missing_locations(module)
