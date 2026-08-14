"""Tests for seeded builds, rename completeness, and one-file packages."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from core.packager import build_onefile
from core.pipeline import protect_path
from core.transforms.rename.renamer import RenamePass

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = REPO_ROOT / "examples" / "hello"

_ALL = [RenamePass()]


def _run(argv: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
    )


def test_name_completeness_module_underscore_functions(tmp_path: Path) -> None:
    source = tmp_path / "src"
    source.mkdir()
    (source / "main.py").write_text(
        "def _helper():\n    return 41\n\ndef _config():\n    return _helper() + 1\n\n"
        "def main():\n    return _config()\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    protect_path(source, out, _ALL)
    text = (out / "main.py").read_text(encoding="utf-8")
    assert "_helper" not in text
    assert "_config" not in text
    assert "def main" not in text
    original = _run([sys.executable, str(source / "main.py")])
    protected = _run([sys.executable, str(out / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_seed_reproducible_builds(tmp_path: Path) -> None:
    def build(dest: Path, seed: int) -> Path:
        dest.mkdir()
        protect_path(EXAMPLE, dest, _ALL, seed=seed)
        return dest

    a1 = build(tmp_path / "a1", 42)
    a2 = build(tmp_path / "a2", 42)
    b = build(tmp_path / "b", 99)

    assert (a1 / "main.py").read_bytes() == (a2 / "main.py").read_bytes()
    assert (a1 / "main.py").read_bytes() != (b / "main.py").read_bytes()


def test_seed_reproducible_onefile(tmp_path: Path) -> None:
    def build(dest: Path, seed: int) -> Path:
        dest.mkdir()
        protect_path(EXAMPLE, dest, _ALL, seed=seed)
        build_onefile(dest, "app", entries=frozenset(), seed=seed)
        return dest / "app.py"

    a1 = build(tmp_path / "a1", 7)
    a2 = build(tmp_path / "a2", 7)
    b = build(tmp_path / "b", 8)
    assert a1.read_bytes() == a2.read_bytes()
    assert a1.read_bytes() != b.read_bytes()


def test_seed_variation_across_passes(tmp_path: Path) -> None:
    """Different seeds must change junk/name noise, not just the key salt."""
    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    out_a.mkdir()
    out_b.mkdir()
    protect_path(EXAMPLE, out_a, _ALL, seed=1)
    protect_path(EXAMPLE, out_b, _ALL, seed=2)
    assert (out_a / "main.py").read_text(encoding="utf-8") != (out_b / "main.py").read_text(
        encoding="utf-8"
    )


def test_onefile_self_contained_runs(tmp_path: Path) -> None:
    build = tmp_path / "build"
    build.mkdir()
    protect_path(EXAMPLE, build, _ALL)
    build_onefile(build, "app", entries=frozenset(), seed=None)
    onefile = build / "app.py"
    assert onefile.is_file()
    leftover = [p for p in build.iterdir() if p.suffix in {".umbra", ".py"} and p != onefile]
    assert leftover == [], f"one-file build leaked files: {leftover}"
    assert not (build / "umbra.manifest.json").exists()
    assert not (build / "_umbra_loader.py").exists()

    original = _run([sys.executable, str(EXAMPLE / "main.py")])
    packaged = _run([sys.executable, str(onefile)])
    assert original.returncode == 0, original.stderr
    assert packaged.returncode == 0, packaged.stderr
    assert original.stdout == packaged.stdout
    as_text = onefile.read_text(encoding="utf-8")
    assert "def greet" not in as_text
    assert "Hello" not in as_text


def _write_tree(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "app.py").write_text(
        'import helper\nif __name__ == "__main__":\n    print(helper.answer())\n',
        encoding="utf-8",
    )
    (root / "helper.py").write_text(
        'def answer():\n    return "sealed-onefile"\n', encoding="utf-8"
    )


def test_onefile_with_imported_dependency(tmp_path: Path) -> None:
    source = tmp_path / "src"
    _write_tree(source)
    build = tmp_path / "build"
    build.mkdir()
    protect_path(source, build, _ALL)
    build_onefile(
        build,
        "app",
        entries=frozenset({"app.py"}),
        seed=None,
    )
    onefile = build / "app.py"
    assert onefile.is_file()
    proc = subprocess.run(
        [sys.executable, str(onefile)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "sealed-onefile\n"
    assert not (build / "helper.py").exists()
    assert not (build / "helper.umbra").exists()
