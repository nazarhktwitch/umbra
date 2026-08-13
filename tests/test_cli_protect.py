"""End-to-end tests for the ``umbra protect`` CLI."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from core.transforms.identity import IdentityPass
from tests.differential.harness import diff_directory, format_outcome

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = REPO_ROOT / "examples" / "hello"


def _run(
    argv: list[str],
    *,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
    )


def test_cli_protect_example_end_to_end(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    result = _run([sys.executable, "-m", "cli.main", "protect", str(EXAMPLE), "--output", str(out)])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "protected main.py" in result.stdout
    assert (out / "main.py").exists()

    original = _run([sys.executable, str(EXAMPLE / "main.py")])
    protected = _run([sys.executable, str(out / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_cli_protect_rejects_missing_source(tmp_path: Path) -> None:
    missing = tmp_path / "nope"
    result = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(missing),
            "--output",
            str(tmp_path / "dist"),
        ]
    )
    assert result.returncode != 0
    assert "not a directory" in result.stderr


def test_cli_flags_select_passes(tmp_path: Path) -> None:
    out_identity = tmp_path / "dist_identity"
    result = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(EXAMPLE),
            "--output",
            str(out_identity),
            "--identity",
        ]
    )
    assert result.returncode == 0, result.stdout + result.stderr
    identity_text = (out_identity / "main.py").read_text(encoding="utf-8")
    assert "import base64" not in identity_text
    assert "def greet" in identity_text
    assert "Hello" in identity_text

    out_none = tmp_path / "dist_none"
    result = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(EXAMPLE),
            "--output",
            str(out_none),
            "--no-rename",
            "--no-strings",
        ]
    )
    assert result.returncode == 0, result.stdout + result.stderr
    none_text = (out_none / "main.py").read_text(encoding="utf-8")
    assert "GREETING" in none_text

    out_default = tmp_path / "dist_default"
    result = _run(
        [
            sys.executable,
            "-m",
            "cli.main",
            "protect",
            str(EXAMPLE),
            "--output",
            str(out_default),
        ]
    )
    assert result.returncode == 0, result.stdout + result.stderr
    default_text = (out_default / "main.py").read_text(encoding="utf-8")
    assert default_text != identity_text
    assert "import base64" in default_text
    assert "Hello" not in default_text

    original = _run([sys.executable, str(EXAMPLE / "main.py")])
    protected = _run([sys.executable, str(out_default / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_cli_flags_disable_new_passes_e2e(tmp_path: Path) -> None:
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
            "--no-constants",
            "--no-junk",
            "--no-control-flow",
            "--no-split",
            "--no-rename",
            "--no-strings",
        ]
    )
    assert result.returncode == 0, result.stdout + result.stderr
    text = (out / "main.py").read_text(encoding="utf-8")
    assert "import base64" not in text
    assert "GREETING" in text
    assert "def greet" in text

    original = _run([sys.executable, str(EXAMPLE / "main.py")])
    protected = _run([sys.executable, str(out / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_cli_protected_output_runs_identically(tmp_path: Path) -> None:
    out = tmp_path / "dist"
    result = _run([sys.executable, "-m", "cli.main", "protect", str(EXAMPLE), "--output", str(out)])
    assert result.returncode == 0, result.stdout + result.stderr
    original = _run([sys.executable, str(EXAMPLE / "main.py")])
    protected = _run([sys.executable, str(out / "main.py")])
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout


def test_example_differential(tmp_path: Path) -> None:
    outcome = diff_directory(EXAMPLE, tmp_path / "dist", [IdentityPass()])
    assert outcome.passed, format_outcome(outcome)
