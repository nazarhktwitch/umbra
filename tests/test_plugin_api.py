"""Plugin API: entry-point discovery and CLI integration."""

from __future__ import annotations

import sys
from importlib.metadata import EntryPoint
from pathlib import Path

import pytest

from plugins import discovered_passes, load_one

SAMPLE = Path(__file__).parent / "plugin_samples"


def _fake_entry(name: str) -> EntryPoint:
    return EntryPoint(
        name=name,
        value="bump_plugin:build_bump",
        group="umbra.passes",
    )


def _fake_entries(*names: str) -> list[EntryPoint]:
    return [_fake_entry(name) for name in names]


def test_discovered_passes_loads_factories(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "path", [str(SAMPLE)] + list(sys.path))
    monkeypatch.setattr("plugins.entry_points", lambda **kw: _fake_entries("sample.bump"))
    passes = discovered_passes()
    assert "sample.bump" in passes
    assert passes["sample.bump"].name == "bump"


def test_load_one_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "path", [str(SAMPLE)] + list(sys.path))
    monkeypatch.setattr("plugins.entry_points", lambda **kw: _fake_entries("sample.bump"))
    loaded = load_one("sample.bump")
    assert loaded.name == "bump"


def test_load_one_unknown_name_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("plugins.entry_points", lambda **kw: _fake_entries())
    try:
        load_one("nope")
    except KeyError as exc:
        assert "nope" in str(exc)
    else:  # pragma: no cover - guard against silent pass
        raise AssertionError("expected KeyError")
