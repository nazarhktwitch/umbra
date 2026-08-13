"""Umbra runtime.

Module-level interface for executed code: :func:`make_function` builds a
protectable function object from compiled Umbra bytecode.

A native Rust executor built from ``runtime/rust`` is preferred when present
(the ``_native`` extension). Without it, the pure-Python reference
interpreter in :mod:`core.vm` is used; both expose the same public API, so
protected modules behave identically either way.
"""

try:
    from ._native import make_function as make_function
except ImportError:  # pragma: no cover - native build not installed
    from core.vm import make_function as make_function

__all__ = ["make_function"]