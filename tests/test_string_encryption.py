"""AES-GCM string sealing and the environment-based build key."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from core.packager import build_encrypted
from core.pipeline import protect_path
from core.transforms.rename.renamer import RenamePass
from core.transforms.strings import StringProtectPass

PASSES = [StringProtectPass(encrypt=True), RenamePass()]

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "hello"


def _run(
    argv: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
        env=env,
    )


def test_sealed_strings_run_identically(tmp_path: Path) -> None:
    build = tmp_path / "build"
    protect_path(EXAMPLE, build, PASSES)
    text = (build / "main.py").read_text(encoding="utf-8")
    assert "Hello" not in text
    assert "GREETING" not in text
    assert "AESGCM" in text
    assert "bytes.fromhex" in text

    original = _run([sys.executable, str(EXAMPLE / "main.py")])
    protected = _run([sys.executable, str(build / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_sealed_strings_seed_reproducible(tmp_path: Path) -> None:
    def build(dest: Path, seed: int) -> None:
        dest.mkdir()
        protect_path(EXAMPLE, dest, PASSES, seed=seed)

    a1 = tmp_path / "a1"
    a2 = tmp_path / "a2"
    b = tmp_path / "b"
    build(a1, 42)
    build(a2, 42)
    build(b, 99)
    assert (a1 / "main.py").read_bytes() == (a2 / "main.py").read_bytes()
    assert (a1 / "main.py").read_bytes() != (b / "main.py").read_bytes()


def test_sealed_strings_with_encrypted_build(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "app.py").write_text(
        'G = "top-secret-string"\ndef main():\n    return G\n',
        encoding="utf-8",
    )
    build = tmp_path / "build"
    reports = protect_path(src, build, PASSES)
    build_encrypted(build, entries=frozenset({"app.py"}), seed=7)
    assert not (build / "app.umbra").exists()
    assert (build / "_umbra_loader.py").is_file()
    entry = reports[0].entries["main"]

    original = subprocess.run(
        [sys.executable, "-c", "import runpy; print(runpy.run_path('app.py')['main']())"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=src,
    )
    protected = subprocess.run(
        [sys.executable, "-c", f"import runpy; print(runpy.run_path('app.py')['{entry}']())"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=build,
    )
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_cli_strings_encrypt_e2e(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    result = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(EXAMPLE),
            "--output",
            str(out),
            "--strings-encrypt",
        ]
    )
    assert result.returncode == 0, result.stdout + result.stderr
    text = (out / "main.py").read_text(encoding="utf-8")
    assert "Hello" not in text
    assert "AESGCM" in text

    original = _run([sys.executable, str(EXAMPLE / "main.py")])
    protected = _run([sys.executable, str(out / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_cli_key_env_sets_build_key(tmp_path: Path) -> None:
    key = bytes(range(32)).hex()
    env = {**os.environ, "UMBRA_TEST_KEY": key}
    out = tmp_path / "dist"
    result = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(EXAMPLE),
            "--output",
            str(out),
            "--embed-encrypted",
            "--key-env",
            "UMBRA_TEST_KEY",
            "--seed",
            "5",
        ],
        cwd=tmp_path,
        env=env,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (out / "_umbra_loader.py").is_file()
    assert (out / "main.py").is_file()
    assert not (out / "main.umbra").exists()

    proc = subprocess.run(
        [sys.executable, str(out / "main.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        cwd=out,
    )
    assert proc.returncode == 0, proc.stderr


def test_cli_key_env_missing_variable(tmp_path: Path) -> None:
    result = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(EXAMPLE),
            "--output",
            str(tmp_path / "dist"),
            "--key-env",
            "UMBRA_NO_SUCH_VAR",
        ],
        cwd=tmp_path,
    )
    assert result.returncode != 0
    assert "UMBRA_NO_SUCH_VAR" in result.stderr


def test_cli_key_env_rejects_bad_hex(tmp_path: Path) -> None:
    env = {**os.environ, "UMBRA_TEST_KEY": "not-hex"}
    result = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(EXAMPLE),
            "--output",
            str(tmp_path / "dist"),
            "--key-env",
            "UMBRA_TEST_KEY",
        ],
        cwd=tmp_path,
        env=env,
    )
    assert result.returncode != 0
    assert "64 hex" in result.stderr or "32 bytes" in result.stderr


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, True),
        ("0" * 64, False),
        ("zz" * 32, True),
        ("ab" * 32, False),
    ],
)
def test_env_key_validation_logic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str | None, expected: bool
) -> None:
    if value is None:
        monkeypatch.delenv("UMBRA_TEST_KEY", raising=False)
    else:
        monkeypatch.setenv("UMBRA_TEST_KEY", value)
    out = tmp_path / "dist"
    result = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(EXAMPLE),
            "--output",
            str(out),
            "--key-env",
            "UMBRA_TEST_KEY",
            "--no-strings",
        ],
        cwd=tmp_path,
    )
    assert (result.returncode != 0) is expected
