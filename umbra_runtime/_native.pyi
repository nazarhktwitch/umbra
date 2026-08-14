"""Stub for the optional native Rust executor extension.

The real module is a compiled ``_native.pyd`` built from ``runtime/rust`` when
the extension wheels are produced. It is not installed in the development
environment, so mypy needs this stub to type the optional import in the parent
package. The public API mirrors :func:`core.vm.make_function`.
"""

from typing import Any

def make_function(
    name: str,
    argnames: tuple[str, ...],
    vararg: str | None,
    kwarg: str | None,
    consts: tuple[object, ...],
    names: tuple[str, ...],
    bytecode: bytes,
    local_count: int,
    module_globals: dict[str, object],
) -> Any:
    """Reconstruct an Umbra ``Function`` from its compiled tables."""
