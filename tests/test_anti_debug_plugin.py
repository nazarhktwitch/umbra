"""Anti-debug plugin: injection, policies, and CLI wiring."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from core.pipeline import protect_path
from plugins.anti_debug import AntiDebugPass, build_anti_debug

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "hello"


def _protect(tmp_path: Path, action: str = "warn") -> Path:
    build = tmp_path / "build"
    protect_path(EXAMPLE, build, [AntiDebugPass(action=action)])
    return build


def _run(
    argv: list[str], *, cwd: Path, env: dict[str, str] | None = None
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


def test_guard_injected_without_breaking_clean_run(tmp_path: Path) -> None:
    build = _protect(tmp_path)
    text = (build / "main.py").read_text(encoding="utf-8")
    assert "gettrace" in text
    assert "UMBRA_ANTIDEBUG_FORCE" in text

    original = _run([sys.executable, str(EXAMPLE / "main.py")], cwd=EXAMPLE)
    protected = _run([sys.executable, str(build / "main.py")], cwd=build)
    assert original.returncode == 0, original.stderr
    assert protected.returncode == 0, protected.stderr
    assert original.stdout == protected.stdout
    assert "analysis environment" not in protected.stderr


def test_tracer_detection_warns_by_default(tmp_path: Path) -> None:
    build = _protect(tmp_path)
    probe = (
        "import sys, runpy\n"
        "def _trace(_frame, _event, _arg):\n"
        "    return _trace\n"
        "sys.settrace(_trace)\n"
        "runpy.run_path('main.py', run_name='__main__')\n"
    )
    proc = _run([sys.executable, "-c", probe], cwd=build)
    assert proc.returncode == 0
    assert "analysis environment detected" in proc.stderr
    assert "tracer" in proc.stderr


def test_tracer_detection_exit_policy(tmp_path: Path) -> None:
    build = _protect(tmp_path, action="exit")
    probe = (
        "import sys, runpy\n"
        "def _trace(_frame, _event, _arg):\n"
        "    return _trace\n"
        "sys.settrace(_trace)\n"
        "runpy.run_path('main.py', run_name='__main__')\n"
    )
    proc = _run([sys.executable, "-c", probe], cwd=build)
    assert proc.returncode != 0
    assert "analysis environment detected" in proc.stderr


def test_env_marker_detection_raise_policy(tmp_path: Path) -> None:
    build = _protect(tmp_path, action="raise")
    env = {**os.environ, "UMBRA_ANTIDEBUG_FORCE": "1"}
    proc = _run([sys.executable, str(build / "main.py")], cwd=build, env=env)
    assert proc.returncode != 0
    assert "RuntimeError" in proc.stderr
    assert "env:UMBRA_ANTIDEBUG_FORCE" in proc.stderr


def test_custom_markers_are_checked(tmp_path: Path) -> None:
    build = tmp_path / "build"
    protect_path(
        EXAMPLE,
        build,
        [AntiDebugPass(action="raise", markers=("MY_CUSTOM_PROBE",))],
    )
    text = (build / "main.py").read_text(encoding="utf-8")
    assert "UMBRA_ANTIDEBUG_FORCE" not in text
    assert "MY_CUSTOM_PROBE" in text
    env = {**os.environ, "MY_CUSTOM_PROBE": "1"}
    proc = _run([sys.executable, str(build / "main.py")], cwd=build, env=env)
    assert proc.returncode != 0


def test_invalid_action_rejected() -> None:
    with pytest.raises(ValueError):
        AntiDebugPass(action="nuke")


def test_factory_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UMBRA_ANTIDEBUG_ACTION", "exit")
    monkeypatch.setenv("UMBRA_ANTIDEBUG_MARKERS", "FOO, BAR ,BAZ")
    plugin = build_anti_debug()
    assert plugin.action == "exit"
    assert plugin.markers == ("FOO", "BAR", "BAZ")


def test_factory_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UMBRA_ANTIDEBUG_ACTION", raising=False)
    monkeypatch.delenv("UMBRA_ANTIDEBUG_MARKERS", raising=False)
    plugin = build_anti_debug()
    assert plugin.action == "warn"
    assert plugin.markers == ("UMBRA_ANTIDEBUG_FORCE",)


def test_entry_point_loaded_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    from importlib.metadata import EntryPoint

    from core.transforms.base import ObfuscationPass
    from plugins import load_one

    entry = EntryPoint(
        name="anti-debug",
        value="plugins.anti_debug:build_anti_debug",
        group="umbra.passes",
    )
    monkeypatch.setattr("plugins.entry_points", lambda **kw: [entry])
    loaded = load_one("anti-debug")
    assert isinstance(loaded, ObfuscationPass)
    assert loaded.name == "anti-debug"
