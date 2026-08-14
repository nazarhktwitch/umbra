"""Anti-debug / anti-analysis plugin.

A built-in ``umbra.passes`` entry point that injects a runtime guard into
every protected module: at import time it probes for a live Python tracer
(``sys.gettrace()``) and for configured environment markers, and reacts with
one of three policies — ``warn`` (default, a non-fatal stderr notice), ``exit``
(``sys.exit(1)``), or ``raise`` (a :class:`RuntimeError`). It is opt-in only:
nothing is injected unless the plugin is loaded via ``--plugin anti-debug``.

Configuration is read at build time from the environment so no code changes
are needed per consumer:

* ``UMBRA_ANTIDEBUG_ACTION`` — one of ``warn`` | ``exit`` | ``raise``.
* ``UMBRA_ANTIDEBUG_MARKERS`` — comma-separated environment variable names to
  probe, e.g. ``KUBERNETES_SERVICE_HOST,PYTHONBREAKPOINT``.

The tracer check is always active. Markers are the extension point for
container/VM/CI detection; keep the default list conservative so legit
production runs are never broken. The guard ships unrenamed because plugins
run after the rename pass; the injected code is the same every time, which is
fine since it contains no secrets.
"""

from __future__ import annotations

import ast
import os
from collections.abc import Sequence

from core.transforms.base import ObfuscationPass, TransformContext, insert_after_prelude
from core.transforms.names import NameGenerator, collect_identifiers

DEFAULT_ACTION = "warn"
DEFAULT_MARKERS: tuple[str, ...] = ("UMBRA_ANTIDEBUG_FORCE",)
_ACTIONS = ("warn", "exit", "raise")

_WARN = "print('umbra: analysis environment detected: ' + {result}, file={sys_alias}.stderr)"
_EXIT = (
    "print('umbra: analysis environment detected: ' + {result}, file={sys_alias}.stderr)\n"
    "    {sys_alias}.exit(1)"
)
_RAISE = "raise RuntimeError('umbra: analysis environment detected: ' + {result})"

_GUARD_SOURCE = (
    "import os as {os_alias}\n"
    "import sys as {sys_alias}\n"
    "def {guard}():\n"
    "    reason = None\n"
    "    if {sys_alias}.gettrace() is not None:\n"
    "        reason = 'tracer'\n"
    "    for marker in ({markers}):\n"
    "        if marker in {os_alias}.environ:\n"
    "            reason = 'env:' + marker\n"
    "    return reason\n"
    "{result} = {guard}()\n"
    "if {result} is not None:\n"
    "    {action}"
)


class AntiDebugPass(ObfuscationPass):
    """Inject an import-time technique/analyzer-detection guard.

    With the default ``warn`` policy a detected tracer or marker only prints a
    notice to stderr and the program keeps running, which never breaks a legit
    run. ``exit`` and ``raise`` make detection fatal.
    """

    name = "anti-debug"

    def __init__(
        self,
        action: str = DEFAULT_ACTION,
        markers: Sequence[str] = DEFAULT_MARKERS,
    ) -> None:
        if action not in _ACTIONS:
            raise ValueError(f"action must be one of {_ACTIONS}, got {action!r}")
        self.action = action
        self.markers = tuple(markers)

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        names = NameGenerator(collect_identifiers(module))
        os_alias = names.fresh_private()
        sys_alias = names.fresh_private()
        guard = names.fresh_private()
        result = names.fresh_private()
        markers = repr(tuple(self.markers)) if self.markers else "()"
        action_line = {
            "warn": _WARN,
            "exit": _EXIT,
            "raise": _RAISE,
        }[self.action].format(result=result, os_alias=os_alias, sys_alias=sys_alias)
        source = _GUARD_SOURCE.format(
            os_alias=os_alias,
            sys_alias=sys_alias,
            guard=guard,
            result=result,
            markers=markers,
            action=action_line,
        )
        statements = ast.parse(source).body
        insert_after_prelude(module, statements)
        ast.fix_missing_locations(module)
        context.warn(f"anti-debug guard injected (policy={self.action})")


def build_anti_debug() -> AntiDebugPass:
    """Zero-argument entry-point factory, configured via the build environment."""
    action = os.environ.get("UMBRA_ANTIDEBUG_ACTION", DEFAULT_ACTION)
    raw_markers = os.environ.get("UMBRA_ANTIDEBUG_MARKERS")
    if raw_markers is None:
        markers = DEFAULT_MARKERS
    else:
        markers = tuple(marker.strip() for marker in raw_markers.split(",") if marker.strip())
    return AntiDebugPass(action=action, markers=markers)
