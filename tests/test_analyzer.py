"""Tests for the static analyzer."""

from __future__ import annotations

import ast
from pathlib import Path

from core.analyzer import FileScan, scan_module, scan_path

_RISKY = """\
import pickle
import inspect


def f(value):
    code = compile('1 + 1', '<s>', 'eval')
    x = eval(value)
    g = globals()
    name = inspect.getsource(f)
    data = pickle.dumps(value)
    obj.__custom__ = 1
    return name
"""

_CLEAN = """\
import math


def area(radius):
    return math.pi * radius * radius
"""


def test_scan_module_detects_risky_constructs() -> None:
    findings = scan_module(ast.parse(_RISKY))
    kinds = {finding.kind for finding in findings}
    assert "code-eval" in kinds
    assert "introspection" in kinds
    assert "serialization" in kinds
    assert "monkeypatch" in kinds
    by_line = {finding.kind: finding.line for finding in findings}
    assert by_line["serialization"] == 10


def test_scan_module_clean_module_has_no_findings() -> None:
    findings = scan_module(ast.parse(_CLEAN))
    assert findings == []


def test_scan_path_gives_one_scan_per_file(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text(_RISKY, encoding="utf-8")
    (tmp_path / "b.py").write_text(_CLEAN, encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.py").write_text(_CLEAN, encoding="utf-8")
    scans = {scan.source.name: scan for scan in scan_path(tmp_path)}
    assert set(scans) == {"a.py", "b.py", "c.py"}
    assert scans["b.py"].clean
    assert not scans["b.py"].findings
    assert scans["a.py"].findings


def test_finding_line_routing() -> None:
    findings = scan_module(ast.parse(_RISKY))
    scan = FileScan(source=Path("fake.py"), findings=findings)
    line_10 = scan.by_line(10)
    assert len(line_10) == 1
    assert line_10[0].kind == "serialization"
