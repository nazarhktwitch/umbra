"""End-to-end tests for the ``umbra protect`` CLI (identity pipeline)."""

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
    result = _run(
        [sys.executable, "-m", "cli.main", "protect", str(EXAMPLE), "--output", str(out)]
    )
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
        [sys.executable, "-m", "cli.main", "protect", str(missing), "--output", str(tmp_path / "dist")]
    )
    assert result.returncode != 0
    assert "not a directory" in result.stderr


def test_example_differential(tmp_path: Path) -> None:
    outcome = diff_directory(EXAMPLE, tmp_path / "dist", [IdentityPass()])
    assert outcome.passed, format_outcome(outcome)
