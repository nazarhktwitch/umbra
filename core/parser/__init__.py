"""Source-level parsing helpers shared by the packager and CLI.

The packager needs to know which modules are entry points: a module that may be
launched directly (``python app.py``) must stay a plain source file, while the
modules it imports can be sealed. Entry points are recognised by the presence
of a top-level ``if __name__ == "__main__":`` guard.
"""

from __future__ import annotations

import ast

__all__ = ["has_entry_guard"]


def has_entry_guard(source: str) -> bool:
    """Return whether ``source`` contains a ``if __name__ == "__main__":`` guard."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return True
    for node in tree.body:
        if not isinstance(node, ast.If):
            continue
        if _is_main_check(node.test):
            return True
    return False


def _is_main_check(test: ast.AST) -> bool:
    if isinstance(test, ast.Compare) and len(test.ops) == 1:
        op = test.ops[0]
        if not isinstance(op, (ast.Eq, ast.Is)):
            return False
        left = _name_literal(test.left)
        right = _name_literal(test.comparators[0])
        return ("__name__", "__main__") in {(left, right), (right, left)}
    return False


def _name_literal(node: ast.AST) -> object:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return node.id
    return None
