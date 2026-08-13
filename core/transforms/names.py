"""High-entropy identifier generation for injected code.

Names are deliberately unreadable keyboard-mash (letters, digits, underscores
in mixed case) so they carry no semantics a human or a simple regex can latch
onto. Every candidate is checked against the identifiers already used by the
module so it can never collide with user code, a Python keyword, or a builtin.
"""

from __future__ import annotations

import ast
import builtins
import keyword
import random
import string

_KEYWORDS = frozenset(keyword.kwlist)
_BUILTINS = frozenset(dir(builtins))

_LEAD = string.ascii_letters
_BODY_CH = string.ascii_letters + string.digits + "_"
_PHRASE_CH = string.ascii_letters + string.digits + "!@#$%^&*()[]{};:,.<>?/`~=-_+\\|\"'"


def collect_identifiers(tree: ast.AST) -> set[str]:
    """Every identifier used anywhere in ``tree``.

    Used as the collision set for generated names: a generated identifier must
    never equal any name that already appears in the module, a Python keyword,
    or a builtin the module may reference.
    """
    collected: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            collected.add(node.id)
        elif isinstance(node, ast.arg):
            collected.add(node.arg)
        elif isinstance(node, ast.alias):
            collected.add(node.name)
            if node.asname:
                collected.add(node.asname)
        elif isinstance(node, ast.keyword):
            if node.arg:
                collected.add(node.arg)
        elif isinstance(node, ast.Attribute):
            collected.add(node.attr)
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            if node.name:
                collected.add(node.name)
        elif isinstance(node, ast.MatchMapping):
            if node.rest:
                collected.add(node.rest)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            collected.add(node.name)
    return collected


class NameGenerator:
    """Draws collision-free high-entropy identifiers."""

    def __init__(self, reserved: set[str]) -> None:
        self._used: set[str] = set(reserved)
        self._used.update(_KEYWORDS)
        self._used.update(_BUILTINS)

    def _fresh_token(self) -> str:
        length = random.randint(10, 16)
        chars = [random.choice(_LEAD)]
        chars.extend(random.choice(_BODY_CH) for _ in range(length - 1))
        token = "".join(chars)
        if not any(c.isdigit() for c in token):
            pos = random.randint(1, len(token) - 1)
            token = token[:pos] + random.choice(string.digits) + token[pos + 1 :]
        return token

    def fresh(self) -> str:
        """Return a new identifier that collides with nothing so far."""
        while True:
            candidate = self._fresh_token()
            if candidate not in self._used:
                self._used.add(candidate)
                return candidate

    def fresh_private(self) -> str:
        """Return a new underscore-prefixed identifier (never shadows builtins)."""
        while True:
            candidate = f"_{self._fresh_token()}"
            if candidate not in self._used:
                self._used.add(candidate)
                return candidate

    def fresh_phrase(self) -> str:
        """Return high-entropy phrase text for string literals (opaque predicates)."""
        return "".join(random.choice(_PHRASE_CH) for _ in range(random.randint(6, 14)))
