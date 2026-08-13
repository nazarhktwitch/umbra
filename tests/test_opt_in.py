"""Per-function opt-in: marker decorator and config-driven selection."""

from __future__ import annotations

import ast
from pathlib import Path

from core.transforms.base import TransformContext
from core.transforms.optin import OptInPass, collect_opt_in, strip_markers


def _module(source: str) -> ast.Module:
    return ast.parse(source)


def _context() -> TransformContext:
    return TransformContext(module_path=Path("<test>"))


def test_config_selects_named_functions() -> None:
    module = _module("def alpha():\n    return 1\n\ndef beta():\n    return 2\n")
    assert collect_opt_in(module, {"alpha"}) == {"alpha"}
    assert collect_opt_in(module, {"beta", "missing"}) == {"beta"}
    assert collect_opt_in(module, set()) == set()


def test_marker_decorator_selects_function() -> None:
    module = _module("import umbra\n\n@umbra.deep\ndef alpha():\n    return 1\n")
    assert collect_opt_in(module, set()) == {"alpha"}


def test_strip_markers_removes_decorator_only() -> None:
    module = _module(
        "import umbra\n\n@umbra.deep\n@functools.lru_cache\ndef alpha():\n    return 1\n"
    )
    strip_markers(module)
    func = module.body[1]
    assert isinstance(func, ast.FunctionDef)
    assert [ast.unparse(d) for d in func.decorator_list] == ["functools.lru_cache"]


def test_opt_in_pass_records_on_context_and_warns() -> None:
    module = _module("import umbra\n@umbra.deep\ndef alpha():\n    return 1\n")
    context = _context()
    OptInPass(set()).transform(module, context)
    assert context.deep_funcs == {"alpha"}
    assert any("alpha" in w for w in context.warnings)
    # marker stripped after pass
    func = module.body[1]
    assert isinstance(func, ast.FunctionDef)
    assert not func.decorator_list


def test_opt_in_pass_merges_config_and_marker() -> None:
    module = _module(
        "import umbra\n@umbra.deep\ndef alpha():\n    return 1\n\ndef beta():\n    return 2\n"
    )
    context = _context()
    OptInPass({"beta"}).transform(module, context)
    assert context.deep_funcs == {"alpha", "beta"}
