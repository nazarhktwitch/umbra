"""Unit tests for the bytecode compiler and the reference interpreter."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from core.compiler import UnsupportedConstruct, compile_function
from core.ir import Function
from core.transforms.base import TransformContext
from core.transforms.vm import VMPass
from core.vm import _Interpreter


def _compile(source: str, *, name: str = "f") -> Function:
    module = ast.parse(source)
    node = next(statement for statement in module.body if isinstance(statement, ast.FunctionDef))
    return Function(code=compile_function(node), globals={})


def _call(source: str, *args: object, name: str = "f") -> object:
    return _compile(source, name=name)(*args)


def test_arithmetic() -> None:
    assert _call("def f(a, b):\n    return (a + b) * 2 - a", 3, 4) == (3 + 4) * 2 - 3


def test_negatives_and_division() -> None:
    assert _call("def f(a):\n    return -a // 2", 7) == -7 // 2


def test_string_concat_and_format() -> None:
    assert _call("def f(a, b):\n    return a + b", "foo", "bar") == "foobar"


def test_list_build_and_index() -> None:
    assert _call("def f(a):\n    xs = [1, 2, 3]\n    return xs[a]", 1) == 2


def test_dict_index() -> None:
    assert _call("def f(k):\n    d = {'a': 1, 'b': 20}\n    return d[k]", "b") == 20


def test_tuple_and_unpack() -> None:
    assert (
        _call(
            "def f():\n    a, b = (1, 2)\n    return a + b",
        )
        == 3
    )


def test_if_else() -> None:
    assert (
        _call("def f(a):\n    if a > 0:\n        return 'pos'\n    else:\n        return 'neg'", 5)
        == "pos"
    )
    assert (
        _call("def f(a):\n    if a > 0:\n        return 'pos'\n    else:\n        return 'neg'", -5)
        == "neg"
    )


def test_if_without_else() -> None:
    assert (
        _call("def f(a):\n    out = 'x'\n    if a > 0:\n        out = 'y'\n    return out", 1)
        == "y"
    )
    assert (
        _call("def f(a):\n    out = 'x'\n    if a > 0:\n        out = 'y'\n    return out", -1)
        == "x"
    )


def test_while_loop() -> None:
    assert (
        _call(
            "def f(n):\n    acc = 0\n    i = 0\n    while i < n:\n        acc += i\n        i += 1\n    return acc",
            5,
        )
        == 10
    )


def test_while_else() -> None:
    assert (
        _call(
            "def f(n):\n    acc = 0\n    i = 0\n    while i < n:\n        acc += 1\n        i += 1\n    else:\n        acc = 99\n    return acc",
            0,
        )
        == 99
    )


def test_for_loop() -> None:
    assert (
        _call(
            "def f(xs):\n    acc = 0\n    for x in xs:\n        acc += x\n    return acc", [1, 2, 3]
        )
        == 6
    )


def test_for_range() -> None:
    assert (
        _call(
            "def f(n):\n    acc = 0\n    for i in range(n):\n        acc = acc + i\n    return acc",
            6,
        )
        == 15
    )


def test_for_nested() -> None:
    source = "def f(a, b):\n    total = 0\n    for x in a:\n        for y in b:\n            total += x * y\n    return total"
    assert _call(source, [1, 2], [3, 4]) == 1 * 3 + 1 * 4 + 2 * 3 + 2 * 4


def test_boolean_and_or() -> None:
    assert _call("def f(a, b):\n    return a and b", "", "x") == ""
    assert _call("def f(a, b):\n    return a and b", "y", "x") == "x"
    assert _call("def f(a, b):\n    return a or b", "", "q") == "q"
    assert _call("def f(a, b):\n    return a or b", "z", "q") == "z"


def test_not_operator() -> None:
    assert _call("def f(a):\n    return not a", 0) is True


def test_comparisons() -> None:
    assert _call("def f(a):\n    return a >= 5", 5) is True
    assert _call("def f(a):\n    return a < 5", 4) is True
    assert _call("def f(a):\n    return a <= 5", 6) is False


def test_equality_and_membership() -> None:
    assert _call("def f(a):\n    return a in [1, 2, 3]", 2) is True
    assert _call("def f(a):\n    return a not in [1, 2, 3]", 9) is True
    assert _call("def f(a):\n    return a is None", None) is True


def test_chained_compare_unsupported() -> None:
    module = ast.parse("def f(a):\n    return 1 < a < 2")
    node = next(s for s in module.body if isinstance(s, ast.FunctionDef))
    with pytest.raises(UnsupportedConstruct):
        compile_function(node)


def test_implicit_none_return() -> None:
    assert _call("def f():\n    x = 1\n") is None


def test_call_parameters_and_varargs() -> None:
    source = "def f(a, b, *rest):\n    return a + b + len(rest)"
    assert _call(source, 1, 2, 3, 4, 5) == 3 + 3


def test_kwargs_call() -> None:
    source = "def f(a):\n    return a + 1"
    module = ast.parse(source)
    node = next(s for s in module.body if isinstance(s, ast.FunctionDef))
    fn = Function(code=compile_function(node), globals={})
    assert fn(a=4) == 5


def test_global_lookup_and_builtin() -> None:
    module = ast.parse("def f():\n    return len('abc')")
    node = next(s for s in module.body if isinstance(s, ast.FunctionDef))
    fn = Function(code=compile_function(node), globals={})
    assert fn() == 3


def test_argument_binding_errors() -> None:
    module = ast.parse("def f(a, b):\n    return a + b")
    node = next(s for s in module.body if isinstance(s, ast.FunctionDef))
    fn = Function(code=compile_function(node), globals={})
    with pytest.raises(TypeError):
        fn(1, 2, 3)
    with pytest.raises(TypeError):
        fn(1)


def test_updates_through_subscript() -> None:
    assert _call("def f(xs):\n    xs[0] = 99\n    return xs[0]", [1]) == 99


def test_unsupported_constructs() -> None:
    for source in (
        "def f():\n    return [x for x in range(3)]",
        "def f():\n    try:\n        return 1\n    except Exception:\n        return 2",
        "def f():\n    val = 1\n    return lambda: val",
        "def f(x):\n    return f'{x}'",
        "def f():\n    with open('/dev/null'):\n        pass",
    ):
        module = ast.parse(source)
        node = next(s for s in module.body if isinstance(s, ast.FunctionDef))
        with pytest.raises(UnsupportedConstruct):
            compile_function(node)


def test_vm_pass_replaces_functions(tmp_path: Path) -> None:
    source = "def add(a, b):\n    return a + b\n\nresult = add(2, 3)\n"
    module = ast.parse(source)
    context = TransformContext(module_path=tmp_path / "m.py")
    VMPass().transform(module, context)
    code = ast.unparse(module)
    assert "import umbra_runtime" in code or "make_function" in code
    assert "def add" not in code

    namespace: dict[str, object] = {"__name__": "__main__", "globals": lambda: namespace}
    exec(compile(ast.parse(code), "<vm>", "exec"), namespace)
    assert namespace["result"] == 5


def test_vm_pass_skips_unsupported(tmp_path: Path) -> None:
    source = "def g():\n    return [x for x in range(2)]\n\ndef h():\n    return 7\n"
    module = ast.parse(source)
    context = TransformContext(module_path=tmp_path / "m.py")
    VMPass().transform(module, context)
    assert any(isinstance(stmt, ast.FunctionDef) and stmt.name == "g" for stmt in module.body)
    assert not any(isinstance(stmt, ast.FunctionDef) and stmt.name == "h" for stmt in module.body)


def test_vm_function_calling_function() -> None:
    module = ast.parse("def inner():\n    return 5\ndef outer():\n    return inner() + 10")
    defs = [s for s in module.body if isinstance(s, ast.FunctionDef)]
    globals_dict: dict[str, object] = {}
    outer = Function(code=compile_function(defs[1]), globals=globals_dict)
    globals_dict["inner"] = Function(code=compile_function(defs[0]), globals=globals_dict)
    assert outer() == 15


def test_interpreter_direct() -> None:
    fn = _compile("def f(a):\n    return a * 3")
    interpreter = _Interpreter(fn)
    assert interpreter.run((4,), {}) == 12
