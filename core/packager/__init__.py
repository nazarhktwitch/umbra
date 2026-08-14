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

from core.crypto import encrypt_source
from core.parser import has_entry_guard

__all__ = [
    "LoaderReport",
    "OneFileReport",
    "PackagedModule",
    "build_encrypted",
    "build_onefile",
    "encrypt_modules",
    "install_loader",
    "write_pyinstaller_spec",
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

_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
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

_ONEFILE_TEMPLATE = """\
\"\"\"Umbra one-file build (generated). Do not edit.

A single self-contained script: every module travels as an AEAD-sealed blob
embedded below and is rehydrated in-memory by the bundled loader, then the
entry point runs as ``__main__``. Run it with ``python FILE_NAME.py``.
\"\"\"

from __future__ import annotations

import base64
import builtins as _builtins
import hashlib
import importlib.util
import sys
from importlib.abc import Loader, MetaPathFinder

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

__all__ = []

_SALT = bytes.fromhex("SALT_HEX")
_MASKED = base64.b64decode("MASKED_B64")
_ENTRY = ENTRY_FULLNAME
_EMBED_BLOCK
_PKG_STMT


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
    def __init__(self, fullname: str) -> None:
        self.fullname = fullname

    def create_module(self, spec) -> None:
        return None

    def exec_module(self, module) -> None:
        blob = _EMBED[self.fullname]
        code = compile(_decode(blob, self.fullname.encode("utf-8")), self.fullname, "exec")
        exec(code, module.__dict__)


class _UmbraFinder(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in _EMBED:
            is_package = fullname in _PKG_FULLNAMES
            spec = importlib.util.spec_from_loader(
                fullname, _UmbraLoader(fullname), is_package=is_package
            )
            if is_package:
                spec.submodule_search_locations = []
            return spec
        return None


def install() -> None:
    if not any(isinstance(finder, _UmbraFinder) for finder in sys.meta_path):
        sys.meta_path.insert(0, _UmbraFinder())


install()


def _main() -> None:
    _src = _decode(_EMBED[_ENTRY], _ENTRY.encode("utf-8"))
    _code = compile(_src, _ENTRY, "exec")
    _ns = _builtins.__dict__.copy()
    _ns.update(
        {
            "__name__": "__main__",
            "__file__": __file__,
            "__cached__": None,
            "__package__": "",
            "__spec__": None,
            "__loader__": None,
        }
    )
    exec(_code, _ns)


if __name__ == "__main__":
    _main()
"""


def _map_block(embedded: dict[str, bytes]) -> str:
    """Render the ``fullname -> sealed blob`` map as a Python literal."""
    lines = []
    for fullname, blob in sorted(embedded.items()):
        blob_literal = base64.b64encode(blob).decode("ascii")
        lines.append(f"    {fullname!r}: base64.b64decode({blob_literal!r}),")
    body = "\n".join(lines)
    return f"_EMBED = {{\n{body}\n}}"


@dataclass(frozen=True)
class PackagedModule:
    """Fate of a single module in the encrypted build."""

    rel: Path
    encrypted: bool


@dataclass
class LoaderReport:
    """Summary of a produced encrypted build."""

    key: bytes
    salt: bytes
    modules: list[PackagedModule] = field(default_factory=list)

    @property
    def sealed_count(self) -> int:
        return sum(1 for module in self.modules if module.encrypted)


@dataclass(frozen=True)
class OneFileReport:
    """Summary of a produced one-file build."""

    key: bytes
    salt: bytes
    entry: str
    embedded: tuple[str, ...]


def _seed_bytes(seed: int | None, label: bytes, size: int) -> bytes:
    if seed is None:
        return secrets.token_bytes(size)
    return hashlib.sha256(f"{seed}:{label.decode('ascii')}".encode()).digest()[:size]


def _derive_key(seed: int | None, key: bytes | None) -> bytes:
    return key if key is not None else _seed_bytes(seed, b"umbra-key", 32)


def _derive_salt(seed: int | None, salt: bytes | None) -> bytes:
    return salt if salt is not None else _seed_bytes(seed, b"umbra-salt", 16)


def _derive_nonce(seed: int | None, fullname: str) -> bytes | None:
    if seed is None:
        return None
    return hashlib.sha256(f"{seed}:nonce:{fullname}".encode()).digest()[:12]


def install_loader(output: Path, key: bytes, salt: bytes | None = None) -> None:
    """Write the loader and its boot hook into ``output`` storing ``key``.

    The key is not embedded verbatim: it is XORed with a one-time pad derived
    from a random salt, so a casual string scan does not reveal it. The loader
    reconstructs the same key at import time. Pass ``salt`` to make the salt
    (and therefore the loader bytes) reproducible.
    """
    salt = _derive_salt(None, salt)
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
    seed: int | None = None,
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
        fullname = _fullname(rel)
        nonce = _derive_nonce(seed, fullname)
        if str(rel) in entries or has_entry_guard(source):
            _boot_entry(path)
            packaged.append(PackagedModule(rel=rel, encrypted=False))
            continue
        sealed = output / rel.with_suffix(_SUFFIX)
        sealed.write_bytes(encrypt_source(key, source, aad=fullname.encode("utf-8"), nonce=nonce))
        path.unlink()
        packaged.append(PackagedModule(rel=rel.with_suffix(_SUFFIX), encrypted=True))
    return packaged


def build_encrypted(
    out: Path,
    key: bytes | None = None,
    entries: frozenset[str] = frozenset(),
    seed: int | None = None,
) -> LoaderReport:
    """Seal an existing protected tree in place.

    ``out`` is expected to be the output of a pass pipeline. Writes the loader
    and boot file, seals every non-entry module as ``.umbra``, and returns a
    report holding the key and per-module fate. ``entries`` is the set of
    original-relative module paths that must stay executable entry points.
    """
    key = _derive_key(seed, key)
    salt = _derive_salt(seed, None)
    install_loader(out, key, salt=salt)
    modules = encrypt_modules(out, key, entries, seed=seed)
    return LoaderReport(key=key, salt=salt, modules=modules)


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


def build_onefile(
    out: Path,
    name: str,
    key: bytes | None = None,
    entries: frozenset[str] = frozenset(),
    seed: int | None = None,
) -> OneFileReport:
    """Produce a single self-contained runnable script from a sealed tree.

    Every module currently on disk under ``out`` is sealed and embedded as a
    base64 literal inside one generated ``<name>.py``. There is no separate
    manifest, loader, sitecustomize, or ``.umbra`` file — the script embeds
    everything and only decodes modules in memory, then runs the entry point
    as ``__main__``. ``entries`` selects which module is the entry point.
    """
    key = _derive_key(seed, key)
    salt = _derive_salt(seed, None)
    embedded: dict[str, bytes] = {}
    packages: set[str] = set()
    guarded: list[str] = []
    entry_rel: str | None = None
    for path in sorted(out.rglob("*.py")):
        rel = path.relative_to(out)
        if path.name in {_LOADER_PY, _SITECUSTOMIZE_PY}:
            continue
        fullname = _fullname(rel)
        source = path.read_text(encoding="utf-8")
        if source.lstrip().startswith(f"import {_LOADER_NAME}"):
            source = source.lstrip().split("\n", 1)[1]
        nonce = _derive_nonce(seed, fullname)
        blob = encrypt_source(key, source, aad=fullname.encode("utf-8"), nonce=nonce)
        embedded[fullname] = blob
        if rel.name == "__init__.py":
            packages.add(fullname)
        if has_entry_guard(source):
            guarded.append(fullname)
    if entries:
        entry_rel = next(
            (_fullname(Path(rel)) for rel in sorted(entries) if _fullname(Path(rel)) in embedded),
            None,
        )
    if entry_rel is None:
        entry_rel = next((n for n in guarded if n == "main"), None)
    if entry_rel is None and guarded:
        entry_rel = guarded[0]
    if entry_rel is None:
        entry_rel = "main" if "main" in embedded else next(iter(sorted(embedded)))

    pad = hashlib.sha256(salt + _PAD_LABEL).digest()
    masked = bytes(left ^ right for left, right in zip(key, pad, strict=True))
    source = _ONEFILE_TEMPLATE
    source = source.replace("SALT_HEX", salt.hex())
    source = source.replace("MASKED_B64", base64.b64encode(masked).decode("ascii"))
    source = source.replace("ENTRY_FULLNAME", repr(entry_rel))
    source = source.replace("_EMBED_BLOCK", _map_block(embedded))
    pkg_repr = ", ".join(repr(pkg) for pkg in sorted(packages))
    source = source.replace("_PKG_STMT", f"_PKG_FULLNAMES = frozenset([{pkg_repr}])")
    source = source.replace("FILE_NAME", name)
    target = out / f"{name}.py"
    target.write_text(source, encoding="utf-8")
    for path in sorted(out.rglob("*.py")):
        if path != target:
            path.unlink()
    for path in sorted(out.rglob("*.umbra")):
        path.unlink()
    return OneFileReport(
        key=key,
        salt=salt,
        entry=entry_rel,
        embedded=tuple(sorted(embedded)),
    )


def _fullname(rel: Path) -> str:
    parts = list(rel.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    parts[-1] = parts[-1].replace(".", "_")
    return ".".join(parts)


_PYINSTALLER_SPEC = """\
# -*- mode: python ; coding: utf-8 -*-
# Generated by Umbra. Build with: pyinstaller --noconfirm umbra.spec

a = Analysis(
    [{entry!r}],
    pathex=[{build!r}],
    binaries=[],
    datas={datas},
    hiddenimports={hidden},
    hookspath=[],
    hooksconfig={{}},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name={name!r},
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name={name!r},
)
"""


def write_pyinstaller_spec(
    out: Path,
    entry: Path,
    spec: Path,
    *,
    name: str | None = None,
) -> None:
    """Write a PyInstaller spec that bundles the sealed tree as a frozen app.

    ``out`` is the encrypted build tree, ``entry`` the entry module (a path
    under ``out``) to freeze, and ``spec`` where the ``.spec`` file is written.
    Every ``.umbra`` blob becomes a data file preserved at its relative path,
    and the loader's frozen-aware ``_ROOT`` (``sys._MEIPASS``) finds them inside
    the bundle at runtime.
    """
    datas: list[tuple[str, str]] = []
    for blob in sorted(out.rglob("*.umbra")):
        rel = blob.relative_to(out)
        datas.append((str(blob), str(rel.parent) if rel.parent != Path(".") else "."))
    display = name or entry.with_suffix("").name
    text = _PYINSTALLER_SPEC.format(
        entry=str(entry),
        build=str(out),
        datas=repr(datas),
        hidden=repr([_LOADER_NAME]),
        name=display,
    )
    spec.write_text(text, encoding="utf-8")
