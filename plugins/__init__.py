"""Umbra plugin registry.

Plugins are discovered through the ``umbra.passes`` entry-point group. An
entry point names a zero-argument factory that returns an
:class:`~core.transforms.base.ObfuscationPass` instance. Installing a package
that registers such an entry point is all that is needed to add passes to the
CLI without touching the core.
"""

from __future__ import annotations

from importlib.metadata import EntryPoint, entry_points

from core.transforms.base import ObfuscationPass

_PLUGIN_GROUP = "umbra.passes"


def _resolve(entry: EntryPoint) -> ObfuscationPass:
    """Load an entry point's value and instantiate the pass it names."""
    value = entry.load()
    if isinstance(value, ObfuscationPass):
        return value
    candidate = value() if not isinstance(value, type) else value()
    if not isinstance(candidate, ObfuscationPass):
        raise TypeError(
            f"plugin {entry.name!r} must produce an ObfuscationPass, got "
            f"{type(candidate).__name__}"
        )
    return candidate


def discovered_passes() -> dict[str, ObfuscationPass]:
    """Return every installed ``umbra.passes`` entry point, keyed by name."""
    discovered: dict[str, ObfuscationPass] = {}
    for entry in entry_points(group=_PLUGIN_GROUP):
        try:
            discovered[entry.name] = _resolve(entry)
        except Exception as exc:  # noqa: BLE001 - a bad plugin must not break the CLI
            raise RuntimeError(f"failed to load plugin {entry.name!r}: {exc}") from exc
    return discovered


def load_one(name: str) -> ObfuscationPass:
    """Load a single plugin by its entry-point name."""
    for entry in entry_points(group=_PLUGIN_GROUP):
        if entry.name == name:
            return _resolve(entry)
    raise KeyError(f"no umbra.passes plugin named {name!r} is installed")