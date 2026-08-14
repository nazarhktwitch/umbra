"""PyInstaller spec generation and a real frozen-build smoke test.

The spec writer in :mod:`core.packager` must place every sealed ``.umbra``
blob at its relative path inside the bundle so that the frozen-aware loader
(``_ROOT`` falling back to ``sys._MEIPASS``) can resolve modules at runtime.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from core.packager import build_encrypted, write_pyinstaller_spec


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


def test_pyinstaller_spec_bundles_sealed_blobs(tmp_path: Path) -> None:
    build = tmp_path / "build"
    _write_tree(build)
    report = build_encrypted(build)
    assert report.sealed_count == 3
    spec = tmp_path / "umbra.spec"
    write_pyinstaller_spec(build, build / "app.py", spec, name="demo")
    text = spec.read_text(encoding="utf-8")
    assert "'_umbra_loader'" in text
    assert repr(str(build / "helper.umbra")) in text
    assert repr(str(build / "util" / "deep.umbra")) in text
    assert "app.py" in text
    assert "upx=False" in text


@pytest.mark.slow
def test_frozen_build_runs(tmp_path: Path) -> None:
    build = tmp_path / "build"
    _write_tree(build)
    build_encrypted(build)
    spec = tmp_path / "umbra.spec"
    write_pyinstaller_spec(build, build / "app.py", spec, name="demo")
    dist = tmp_path / "dist"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--log-level",
            "ERROR",
            str(spec),
            "--distpath",
            str(dist),
            "--workpath",
            str(tmp_path / "work"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=tmp_path,
    )
    assert proc.returncode == 0, proc.stderr
    suffix = ".exe" if sys.platform == "win32" else ""
    exe = dist / "demo" / ("demo" + suffix)
    assert exe.is_file()
    run = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=tmp_path,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == "42\nsealed\n"
    sealed = dist / "demo" / "_internal" / "helper.umbra"
    payload = bytearray(sealed.read_bytes())
    payload[30] ^= 0xFF
    sealed.write_bytes(bytes(payload))
    tampered = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=tmp_path,
    )
    assert tampered.returncode != 0
    assert "authentication" in tampered.stderr
