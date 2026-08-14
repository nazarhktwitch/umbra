"""Replace string literals with calls to a runtime decoder.

The decoder is emitted once per module and expands every protected literal
from a sealed payload. Two modes:

* ``encrypt=False`` (default) base64-encodes each literal — cheap, no runtime
  dependencies beyond ``base64``.
* ``encrypt=True`` AES-256-GCM seals each literal with a per-build key; the
  key travels embedded (XORed with a salt-derived pad) inside the helper, so
  the build stays self-contained with no extra files. This is the
  "encrypted strings" mode and requires ``cryptography`` at runtime.

Only plain string constants are rewritten; docstrings, annotations, pattern
constants, and f-string parts are left intact so that the protected module
behaves exactly like the original.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import secrets
from collections.abc import Callable

from core.crypto import encrypt
from core.transforms.base import ObfuscationPass, TransformContext
from core.transforms.names import NameGenerator, collect_identifiers

_PAD_LABEL = b"umbra-str-pad"
_NONCE_LENGTH = 12
_KEY_BYTES = 32
_SALT_BYTES = 16

_HELPER_BODY = (
    "def {name}(payload):\n"
    "    import base64\n"
    "    return base64.b64decode(payload.encode('utf-8')).decode('utf-8')\n"
)

_HELPER_AEAD_BODY = (
    "def {name}(payload):\n"
    "    import base64\n"
    "    import hashlib\n"
    "    from cryptography.hazmat.primitives.ciphers.aead import AESGCM\n"
    "    raw = base64.b64decode(payload)\n"
    "    pad = hashlib.sha256({salt_name} + b'umbra-str-pad').digest()\n"
    "    key = bytes(a ^ b for a, b in zip({mask_name}, pad, strict=True))\n"
    "    return AESGCM(key).decrypt(raw[:{nonce_len}], raw[{nonce_len}:], None).decode('utf-8')\n"
)

_SALT_ASSIGN = "{salt_name} = bytes.fromhex('{salt_hex}')\n"
_MASK_ASSIGN = "{mask_name} = bytes.fromhex('{mask_hex}')\n"


def _encode(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def _derive(seed: int | None, label: bytes, size: int) -> bytes:
    if seed is None:
        return secrets.token_bytes(size)
    return hashlib.sha256(f"{seed}:{label.decode('ascii')}".encode()).digest()[:size]


def _is_plain_string(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


class _StringRewriter(ast.NodeTransformer):
    """Rewrites plain string constants into decoder calls.

    ``key`` is ``None`` for the base64 mode. For the AEAD mode it is the
    AES-256 key, and ``nonce_factory`` is a zero-argument callable returning a
    fresh 12-byte nonce per protected literal (must never repeat under the
    same key).
    """

    def __init__(
        self,
        helper_name: str,
        key: bytes | None = None,
        nonce_factory: Callable[[], bytes] | None = None,
    ) -> None:
        self.helper_name = helper_name
        self.key = key
        self.nonce_factory = nonce_factory
        self._in_annotation = 0
        self._skip = False

    def _protect(self, value: str) -> ast.Call:
        if self.key is None:
            encoded = _encode(value)
        else:
            assert self.nonce_factory is not None
            sealed = encrypt(self.key, value.encode("utf-8"), nonce=self.nonce_factory())
            encoded = base64.b64encode(sealed).decode("ascii")
        return ast.Call(
            func=ast.Name(id=self.helper_name, ctx=ast.Load()),
            args=[ast.Constant(value=encoded)],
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
    are deliberately left untouched, as are f-string fragments. With
    ``encrypt=True`` the literals are sealed with AES-256-GCM instead of being
    base64-encoded.
    """

    name = "strings"

    def __init__(self, encrypt: bool = False) -> None:
        self.encrypt = encrypt

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        names = NameGenerator(collect_identifiers(module))
        helper_name = names.fresh()
        if not self.encrypt:
            rewriter = _StringRewriter(helper_name)
            helper = ast.parse(_HELPER_BODY.format(name=helper_name)).body
        else:
            seed = context.seed
            salt_name = names.fresh_private()
            mask_name = names.fresh_private()
            key = _derive(seed, b"umbra-strings-key", _KEY_BYTES)
            salt = _derive(seed, b"umbra-strings-salt", _SALT_BYTES)
            pad = hashlib.sha256(salt + _PAD_LABEL).digest()
            masked = bytes(left ^ right for left, right in zip(key, pad, strict=True))
            counter = [0]

            def nonce_factory() -> bytes:
                index = counter[0]
                counter[0] += 1
                return _derive(seed, f"umbra-strings-nonce:{index}".encode(), _NONCE_LENGTH)

            rewriter = _StringRewriter(helper_name, key=key, nonce_factory=nonce_factory)
            helper = ast.parse(
                _HELPER_AEAD_BODY.format(
                    name=helper_name,
                    salt_name=salt_name,
                    mask_name=mask_name,
                    nonce_len=_NONCE_LENGTH,
                )
            ).body
            helper = (
                ast.parse(
                    _SALT_ASSIGN.format(salt_name=salt_name, salt_hex=salt.hex())
                    + _MASK_ASSIGN.format(mask_name=mask_name, mask_hex=masked.hex())
                ).body
                + helper
            )
        rewriter.visit(module)
        _insert_after_prelude(module, helper)
        ast.fix_missing_locations(module)
