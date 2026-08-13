"""AEAD sealing and the encrypted-build loader."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from core.crypto import CryptoError, decrypt, decrypt_source, encrypt, encrypt_source, new_key
from core.packager import build_encrypted, install_loader
from core.parser import has_entry_guard

KEY = bytes(range(32))


def test_roundtrip() -> None:
    payload = encrypt(KEY, b"secret payload")
    assert payload != b"secret payload"
    assert decrypt(KEY, payload) == b"secret payload"


def test_source_roundtrip() -> None:
    source = "def f():\n    return 1\n"
    assert decrypt_source(KEY, encrypt_source(KEY, source)) == source


def test_tamper_detected() -> None:
    payload = bytearray(encrypt(KEY, b"data"))
    payload[20] ^= 0xFF
    with pytest.raises(CryptoError):
        decrypt(KEY, bytes(payload))


def test_wrong_key_rejected() -> None:
    with pytest.raises(CryptoError):
        decrypt(new_key(), encrypt(KEY, b"data"))


def test_aad_bound() -> None:
    sealed = encrypt(KEY, b"data", aad=b"module.name")
    with pytest.raises(CryptoError):
        decrypt(KEY, sealed, aad=b"other.name")
    assert decrypt(KEY, sealed, aad=b"module.name") == b"data"


def test_bad_key_length_rejected() -> None:
    with pytest.raises(CryptoError):
        encrypt(b"short", b"data")
    with pytest.raises(CryptoError):
        decrypt(b"short", encrypt(KEY, b"data"))


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('if __name__ == "__main__":\n    main()\n', True),
        ('if "__main__" == __name__:\n    main()\n', True),
        ("import os\n", False),
        ("def _guard():\n    return __name__ == '__main__'\n", False),
        ("not python at all {\n", True),
    ],
)
def test_entry_guard(source: str, expected: bool) -> None:
    assert has_entry_guard(source) is expected


def _write_tree(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "app.py").write_text(
        "import helper\nimport util.deep\n"
        'if __name__ == "__main__":\n'
        "    helper.say()\n"
        "    print(util.deep.MARKER)\n",
        encoding="utf-8",
    )
    (root / "helper.py").write_text(
        "def say():\n    print(helper_value)\n\nhelper_value = 6 * 7\n",
        encoding="utf-8",
    )
    (root / "util").mkdir()
    (root / "util" / "__init__.py").write_text("", encoding="utf-8")
    (root / "util" / "deep.py").write_text('MARKER = "sealed"\n', encoding="utf-8")


def _run_entry(entry: Path) -> str:
    proc = subprocess.run(
        [sys.executable, str(entry)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def test_encrypted_build_runs(tmp_path: Path) -> None:
    build = tmp_path / "build"
    _write_tree(build)
    report = build_encrypted(build)
    assert report.sealed_count == 3
    assert (build / "helper.umbra").is_file()
    assert not (build / "helper.py").exists()
    assert (build / "util" / "deep.umbra").is_file()
    assert (build / "util" / "deep.py").exists() is False
    assert (build / "app.py").is_file()
    assert (build / "_umbra_loader.py").is_file()
    assert (build / "sitecustomize.py").is_file()
    assert _run_entry(build / "app.py") == "42\nsealed\n"


def test_encrypted_build_tampering_breaks_import(tmp_path: Path) -> None:
    build = tmp_path / "build"
    _write_tree(build)
    build_encrypted(build)
    sealed = build / "helper.umbra"
    payload = bytearray(sealed.read_bytes())
    payload[30] ^= 0xFF
    sealed.write_bytes(bytes(payload))
    proc = subprocess.run(
        [sys.executable, str(build / "app.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode != 0
    assert "authentication" in proc.stderr


def test_install_loader_key_is_reused(tmp_path: Path) -> None:
    key = new_key()
    out = tmp_path / "out"
    out.mkdir()
    install_loader(out, key)
    loader = (out / "_umbra_loader.py").read_text(encoding="utf-8")
    assert "SALT_HEX" not in loader
    assert "MASKED_B64" not in loader
    assert key.hex() not in loader
