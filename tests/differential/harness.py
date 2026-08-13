"""Differential testing harness.

Compares the behavior of a module across two builds (e.g. original source vs.
a protected build) by running each in a fresh subprocess and comparing the
return value, stdout, and any raised exception.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from core.pipeline import ModuleReport, protect_path
from core.transforms.base import ObfuscationPass

_CASE_PROBE = r"""
import contextlib
import io
import runpy
import sys

_path = sys.argv[1]
_entry = sys.argv[2] if len(sys.argv) > 2 else "main"
_buf = io.StringIO()
try:
    with contextlib.redirect_stdout(_buf):
        _ns = runpy.run_path(_path, run_name="__umbra_case__")
        _main = _ns.get(_entry)
        if _main is None:
            _status, _value, _exc = "no_main", "", ""
        else:
            _result = _main()
            _status, _value, _exc = "ok", repr(_result), ""
    print("UMBRA_STATUS " + _status)
    print("UMBRA_VALUE " + _value)
    print("UMBRA_EXCMSG " + repr(_exc))
    print("UMBRA_STDOUT " + repr(_buf.getvalue()))
except BaseException as _e:
    print("UMBRA_STATUS exc")
    print("UMBRA_VALUE " + repr(type(_e).__name__))
    print("UMBRA_EXCMSG " + repr(str(_e)))
    print("UMBRA_STDOUT " + repr(_buf.getvalue()))
"""


@dataclass(frozen=True)
class CaseResult:
    """Canonical outcome of running one module."""

    status: str
    value: object
    exc_msg: str
    stdout: str


@dataclass(frozen=True)
class CaseFailure:
    """A module whose behavior differed between two builds."""

    module: Path
    original: CaseResult
    protected: CaseResult
    diffs: tuple[str, ...]


@dataclass(frozen=True)
class DiffOutcome:
    """Result of diffing an entire source tree against its protected build."""

    reports: tuple[ModuleReport, ...]
    failures: tuple[CaseFailure, ...]

    @property
    def passed(self) -> bool:
        return not self.failures


def _unpack_repr(raw: str) -> object:
    try:
        return ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        return raw


def _as_str(value: object) -> str:
    return value if isinstance(value, str) else str(value)


def run_case(module: Path, *, entry: str = "main", timeout: float = 120.0) -> CaseResult:
    """Run a single module in a subprocess and capture its behavior."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _CASE_PROBE, str(module), entry],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return CaseResult(status="timeout", value="", exc_msg="", stdout="")

    fields: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if line.startswith("UMBRA_"):
            key, _, payload = line.partition(" ")
            fields[key] = payload

    if "UMBRA_STATUS" not in fields:
        return CaseResult(
            status=f"crash:{proc.returncode}",
            value="",
            exc_msg="",
            stdout=_as_str(_unpack_repr(fields.get("UMBRA_STDOUT", "''"))),
        )
    status = fields["UMBRA_STATUS"]
    value = _unpack_repr(fields.get("UMBRA_VALUE", "''"))
    exc_msg = _as_str(_unpack_repr(fields.get("UMBRA_EXCMSG", "''")))
    stdout = _as_str(_unpack_repr(fields.get("UMBRA_STDOUT", "''")))
    return CaseResult(status=status, value=value, exc_msg=exc_msg, stdout=stdout)


def compare_cases(original: CaseResult, protected: CaseResult) -> tuple[bool, list[str]]:
    """Compare two runs, returning ``(ok, differences)``."""
    diffs: list[str] = []
    if original.status != protected.status:
        diffs.append(f"status {original.status!r} != {protected.status!r}")
    if original.value != protected.value:
        diffs.append(f"value {original.value!r} != {protected.value!r}")
    if original.exc_msg != protected.exc_msg:
        diffs.append(f"exception message {original.exc_msg!r} != {protected.exc_msg!r}")
    if original.stdout != protected.stdout:
        diffs.append(f"stdout {original.stdout!r} != {protected.stdout!r}")
    return (not diffs, diffs)


def diff_directory(
    source: Path,
    output: Path,
    passes: Sequence[ObfuscationPass],
) -> DiffOutcome:
    """Protect ``source`` into ``output`` and diff every module behaviorally."""
    reports = protect_path(source, output, passes)
    entries_by_rel: dict[str, dict[str, str]] = {
        str(report.output.relative_to(output)): report.entries for report in reports
    }
    failures: list[CaseFailure] = []
    for case in sorted(source.rglob("*.py")):
        rel = case.relative_to(source)
        protected = output / rel
        entry = entries_by_rel.get(str(rel), {}).get("main", "main")
        original_result = run_case(case, entry="main")
        protected_result = run_case(protected, entry=entry)
        ok, diffs = compare_cases(original_result, protected_result)
        if not ok:
            failures.append(
                CaseFailure(
                    module=case,
                    original=original_result,
                    protected=protected_result,
                    diffs=tuple(diffs),
                )
            )
    return DiffOutcome(reports=tuple(reports), failures=tuple(failures))


def format_failure(
    module: Path,
    original: CaseResult,
    protected: CaseResult,
    diffs: Sequence[str],
) -> str:
    """Render a single differential failure for humans."""
    lines = [
        f"FAIL {module}",
        f"    original:  status={original.status!r} value={original.value!r} "
        f"exc={original.exc_msg!r} stdout={original.stdout!r}",
        f"    protected: status={protected.status!r} value={protected.value!r} "
        f"exc={protected.exc_msg!r} stdout={protected.stdout!r}",
    ]
    lines.extend(f"    {diff}" for diff in diffs)
    return "\n".join(lines)


def format_outcome(outcome: DiffOutcome) -> str:
    """Render a full differential run for humans."""
    lines = [
        f"protected {len(outcome.reports)} module(s), "
        f"{len(outcome.failures)} differential failure(s)"
    ]
    lines.extend(
        format_failure(f.module, f.original, f.protected, f.diffs) for f in outcome.failures
    )
    return "\n".join(lines)
