"""Encrypted-build packager.

Produces a runnable copy where every non-entry module is sealed with AEAD and
only decoded in-memory by a generated import-time loader. Entry points (modules
with an ``if __name__ == "__main__"`` guard) stay plain source so they can be
launched directly with ``python``.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from core.crypto import encrypt_source, new_key
from core.parser import has_entry_guard

__all__ = [
    "LoaderReport",
    "PackagedModule",
    "build_encrypted",
    "encrypt_modules",
    "install_loader",
]

_LOADER_NAME = "_umbra_loader"
_LOADER_PY = f"{_LOADER_NAME}.py"
_SITECUSTOMIZE_PY = "sitecustomize.py"
_SUFFIX = ".umbra"
_PAD_LABEL = b"umbra-key-pad"

_TEMPLATE = """\
\"\"\"Umbra module loader (generated). Do not edit.

Decodes AEAD-sealed modules from this tree during import and rehydrates them
as regular Python modules. Installs itself once on ``sys.meta_path``; works
because ``sitecustomize.py`` imports it before any user code runs.
\"\"\"

from __future__ import annotations

import base64
import hashlib
import importlib.util
import sys
from importlib.abc import Loader, MetaPathFinder
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

__all__ = ["install"]

_ROOT = Path(__file__).resolve().parent
_SUFFIX = ".umbra"
_SALT = bytes.fromhex("SALT_HEX")
_MASKED = base64.b64decode("MASKED_B64")


def _key() -> bytes:
    pad = hashlib.sha256(_SALT + b"umbra-key-pad").digest()
    return bytes(left ^ right for left, right in zip(_MASKED, pad))


def _decode(payload: bytes, aad: bytes) -> bytes:
    nonce = payload[:12]
    try:
        return AESGCM(_key()).decrypt(nonce, payload[12:], aad)
    except InvalidTag as exc:
        raise ImportError("umbra: module failed authentication") from exc


class _UmbraLoader(Loader):
    def __init__(self, blob: Path, aad: bytes) -> None:
        self.blob = blob
        self.aad = aad

    def create_module(self, spec) -> None:
        return None

    def exec_module(self, module) -> None:
        code = compile(_decode(self.blob.read_bytes(), self.aad), str(self.blob), "exec")
        exec(code, module.__dict__)


class _UmbraFinder(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        rel = Path(*fullname.split(".")).name
        roots = list(path) if path is not None else [_ROOT]
        for root in roots:
            blob = Path(root) / (rel + _SUFFIX)
            if blob.is_file():
                return importlib.util.spec_from_loader(
                    fullname, _UmbraLoader(blob, fullname.encode("utf-8"))
                )
            initializer = Path(root) / rel / ("__init__" + _SUFFIX)
            if initializer.is_file():
                spec = importlib.util.spec_from_loader(
                    fullname,
                    _UmbraLoader(initializer, fullname.encode("utf-8")),
                    is_package=True,
                )
                spec.submodule_search_locations = [str(Path(root) / rel)]
                return spec
        return None


def install() -> None:
    if not any(isinstance(finder, _UmbraFinder) for finder in sys.meta_path):
        sys.meta_path.insert(0, _UmbraFinder())


install()
"""


@dataclass(frozen=True)
class PackagedModule:
    """Fate of a single module in the encrypted build."""

    rel: Path
    encrypted: bool


@dataclass
class LoaderReport:
    """Summary of a produced encrypted build."""

    key: bytes
    modules: list[PackagedModule] = field(default_factory=list)

    @property
    def sealed_count(self) -> int:
        return sum(1 for module in self.modules if module.encrypted)


def install_loader(output: Path, key: bytes) -> None:
    """Write the loader and its boot hook into ``output`` storing ``key``.

    The key is not embedded verbatim: it is XORed with a one-time pad derived
    from a random salt, so a casual string scan does not reveal it. The loader
    reconstructs the same key at import time.
    """
    salt = secrets.token_bytes(16)
    pad = hashlib.sha256(salt + _PAD_LABEL).digest()
    masked = bytes(left ^ right for left, right in zip(key, pad, strict=True))
    loader = _TEMPLATE.replace("SALT_HEX", salt.hex()).replace(
        "MASKED_B64", base64.b64encode(masked).decode("ascii")
    )
    (output / _LOADER_PY).write_text(loader, encoding="utf-8")
    boot = (
        '"""Boot umbrella: install the Umbra module loader for any process '
        'started in this tree."""\n'
        "from _umbra_loader import install\n"
        "\n"
        "install()\n"
    )
    (output / _SITECUSTOMIZE_PY).write_text(boot, encoding="utf-8")


def encrypt_modules(
    output: Path,
    key: bytes,
    entries: frozenset[str] = frozenset(),
) -> list[PackagedModule]:
    """Seal every non-entry ``.py`` module under ``output`` in place.

    Entry points (``entries`` of original-relative paths, or files still
    guarded by ``if __name__ == "__main__"``) and generated loader files are
    left as plain source. Sealed modules are renamed to ``.umbra``.
    """
    packaged: list[PackagedModule] = []
    for path in sorted(output.rglob("*.py")):
        rel = path.relative_to(output)
        if path.name in {_LOADER_PY, _SITECUSTOMIZE_PY}:
            continue
        source = path.read_text(encoding="utf-8")
        if str(rel) in entries or has_entry_guard(source):
            _boot_entry(path)
            packaged.append(PackagedModule(rel=rel, encrypted=False))
            continue
        sealed = output / rel.with_suffix(_SUFFIX)
        sealed.write_bytes(encrypt_source(key, source, aad=_fullname(rel).encode("utf-8")))
        path.unlink()
        packaged.append(PackagedModule(rel=rel.with_suffix(_SUFFIX), encrypted=True))
    return packaged


def build_encrypted(
    out: Path,
    key: bytes | None = None,
    entries: frozenset[str] = frozenset(),
) -> LoaderReport:
    """Seal an existing protected tree in place.

    ``out`` is expected to be the output of a pass pipeline. Writes the loader
    and boot file, seals every non-entry module as ``.umbra``, and returns a
    report holding the key and per-module fate. ``entries`` is the set of
    original-relative module paths that must stay executable entry points.
    """
    key = key or new_key()
    install_loader(out, key)
    modules = encrypt_modules(out, key, entries)
    return LoaderReport(key=key, modules=modules)


def _boot_entry(path: Path) -> None:
    """Prepend the loader import to an entry module.

    ``sitecustomize`` is only auto-imported when the working directory is on
    ``sys.path`` at interpreter start; a script launched by absolute path does
    not trigger it. Injecting the import guarantees the finder is installed
    before the entry module resolves any sealed dependency.
    """
    if (
        path.read_text(encoding="utf-8", errors="ignore")
        .lstrip()
        .startswith(f"import {_LOADER_NAME}")
    ):
        return
    boot = f"import {_LOADER_NAME}  # umbra loader\n"
    path.write_text(boot + path.read_text(encoding="utf-8"), encoding="utf-8")


def _fullname(rel: Path) -> str:
    parts = list(rel.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    parts[-1] = parts[-1].replace(".", "_")
    return ".".join(parts)
