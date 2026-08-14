"""Alias imported modules so usages like ``time.sleep`` become unreadable.

A plain ``import time`` leaves the module name and every attribute call
(``time.sleep``, ``os.name``) human-readable. This pass rewrites each eligible
binding to a high-entropy alias — ``import time as _Xy1a2`` — and rewrites every
reference, hiding which standard or third-party modules the program uses.

Safety rules (an import is skipped, not guessed):
- only non-dotted ``import X`` and single-name ``from X import Y`` bindings;
- the name must not be rebound anywhere (assignment, parameter, for/with/match
  targets, comprehension variable, def/class name, another import asname);
- the name must not be exported via ``__all__``;
- the name must not appear as a string literal anywhere, since code may be
  referring to it dynamically (``getattr(module, "sleep")``).
"""

from __future__ import annotations

import ast

from core.transforms.base import ObfuscationPass, TransformContext
from core.transforms.names import NameGenerator, collect_identifiers


def _string_literals(tree: ast.AST) -> set[str]:
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def _bound_names(module: ast.Module) -> set[str]:
    """Every name rebound somewhere as a store/param/target/def-name."""
    bound: set[str] = set()
    for node in ast.walk(module):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound.add(node.id)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.alias) and node.asname:
            bound.add(node.asname)
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            if node.name:
                bound.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bound.add(node.rest)
    return bound


class _Aliaser(ast.NodeTransformer):
    def __init__(self, aliases: dict[str, str]) -> None:
        self.aliases = aliases

    def visit_Import(self, node: ast.Import) -> ast.Import:
        for alias in node.names:
            if alias.asname is None and alias.name in self.aliases:
                alias.asname = self.aliases[alias.name]
        return node

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.ImportFrom:
        for alias in node.names:
            if alias.asname is None and alias.name in self.aliases:
                alias.asname = self.aliases[alias.name]
        return node

    def visit_Name(self, node: ast.Name) -> ast.Name:
        if isinstance(node.ctx, ast.Load) and node.id in self.aliases:
            node.id = self.aliases[node.id]
        return node


class ImportAliasPass(ObfuscationPass):
    """Alias imported module bindings and rewrite all references."""

    name = "import-alias"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        strings = _string_literals(module)
        bound = _bound_names(module)
        exports = self._exported(module)
        names = NameGenerator(collect_identifiers(module))
        aliases: dict[str, str] = {}
        for statement in module.body:
            if isinstance(statement, ast.Import):
                for alias in statement.names:
                    if alias.asname or "." in alias.name:
                        continue
                    if self._eligible(alias.name, strings, bound, exports):
                        aliases[alias.name] = names.fresh_private()
            elif isinstance(statement, ast.ImportFrom):
                if statement.module is None or statement.module.startswith("."):
                    continue
                if statement.module == "__future__":
                    continue
                if any(imported.name == "*" for imported in statement.names):
                    continue
                for imported in statement.names:
                    if imported.asname or not self._eligible(
                        imported.name, strings, bound, exports
                    ):
                        continue
                    aliases[imported.name] = names.fresh_private()
        if aliases:
            _Aliaser(aliases).visit(module)

    def _eligible(
        self,
        name: str,
        strings: set[str],
        bound: set[str],
        exports: set[str],
    ) -> bool:
        if name.startswith("_") or name in exports:
            return False
        return not (name in bound or name in strings)

    @staticmethod
    def _exported(module: ast.Module) -> set[str]:
        exported: set[str] = set()
        for statement in module.body:
            if (
                isinstance(statement, ast.Assign)
                and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name)
                and statement.targets[0].id == "__all__"
            ):
                for element in ast.walk(statement.value):
                    if isinstance(element, ast.Constant) and isinstance(element.value, str):
                        exported.add(element.value)
        return exported
