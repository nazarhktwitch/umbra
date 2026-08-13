"""Reference VM: a pure-Python interpreter for Umbra bytecode.

Executes :class:`~core.ir.Function` objects produced by the compiler. The
interpreter is the behavioral spec for the native ``umbra_runtime`` extension:
the Rust runtime must produce identical results, exceptions, and side effects
for the same bytecode.
"""

from __future__ import annotations

import builtins
import operator
from typing import Any

from core.compiler import UnsupportedConstruct
from core.ir import CodeObject, Function

_BINOP = {
    0x01: operator.add,
    0x02: operator.sub,
    0x03: operator.mul,
    0x04: operator.truediv,
    0x05: operator.floordiv,
    0x06: operator.mod,
    0x07: operator.pow,
    0x08: operator.and_,
    0x09: operator.or_,
    0x0A: operator.xor,
    0x0B: operator.lshift,
    0x0C: operator.rshift,
}

_UNOP = {
    0x01: operator.pos,
    0x02: operator.neg,
    0x03: operator.not_,
    0x04: operator.invert,
}

_COMPARE = {
    0x01: operator.eq,
    0x02: operator.ne,
    0x03: operator.lt,
    0x04: operator.le,
    0x05: operator.gt,
    0x06: operator.ge,
    0x07: operator.is_,
    0x08: operator.is_not,
    0x09: lambda lhs, rhs: lhs in rhs,
    0x0A: lambda lhs, rhs: lhs not in rhs,
}


class _Return(Exception):
    """Internal signal carrying a ``RETURN_VALUE`` operand."""


class _Interpreter:
    """A single invocation frame over one ``Function``."""

    def __init__(self, function: Function) -> None:
        self.function = function
        self.code: CodeObject = function.code
        self.globals = function.globals
        self.locals: list[Any] = [None] * self.code.local_count
        self.stack: list[Any] = []
        self.ip = 0

    def _bind(self, args: tuple[object, ...], kwargs: dict[str, object]) -> None:
        code = self.code
        number = len(code.argnames)
        if len(args) > number and code.vararg is None:
            raise TypeError(
                f"{code.name}() takes {number} positional argument{'s' if number != 1 else ''} "
                f"but {len(args)} were given"
            )
        for index, name in enumerate(code.argnames):
            if index < len(args):
                self.locals[index] = args[index]
            elif name in kwargs:
                self.locals[index] = kwargs.pop(name)
            else:
                raise TypeError(f"{code.name}() missing required argument: {name!r}")
        if code.vararg is not None:
            slot = number
            self.locals[slot] = args[number:]
        if code.kwarg is not None:
            slot = number + (1 if code.vararg is not None else 0)
            self.locals[slot] = kwargs
            return
        if kwargs:
            raise TypeError(
                f"{code.name}() got an unexpected keyword argument {kwargs.popitem()[0]!r}"
            )

    def _global(self, index: int) -> object:
        name = self.code.names[index]
        try:
            return self.globals[name]
        except KeyError:
            return getattr(builtins, name)

    def run(self, args: tuple[object, ...], kwargs: dict[str, object]) -> object:
        self._bind(args, dict(kwargs))
        bc = self.code.bytecode
        try:
            while True:
                op = bc[self.ip]
                self.ip += 1
                if op == 0x00:  # NOP
                    continue
                if op == 0x10:  # PUSH_CONST u16
                    index = int.from_bytes(bc[self.ip : self.ip + 2], "big")
                    self.ip += 2
                    self.stack.append(self.code.consts[index])
                elif op == 0x11:  # LOAD_FAST u8
                    index = bc[self.ip]
                    self.ip += 1
                    self.stack.append(self.locals[index])
                elif op == 0x12:  # STORE_FAST u8
                    index = bc[self.ip]
                    self.ip += 1
                    self.locals[index] = self.stack.pop()
                elif op == 0x13:  # LOAD_GLOBAL u8
                    index = bc[self.ip]
                    self.ip += 1
                    self.stack.append(self._global(index))
                elif op == 0x14:  # STORE_GLOBAL u8
                    index = bc[self.ip]
                    self.ip += 1
                    self.globals[self.code.names[index]] = self.stack.pop()
                elif op == 0x15:  # LOAD_ATTR u8
                    index = bc[self.ip]
                    self.ip += 1
                    target = self.stack.pop()
                    self.stack.append(getattr(target, self.code.names[index]))
                elif op == 0x16:  # STORE_ATTR u8
                    index = bc[self.ip]
                    self.ip += 1
                    target = self.stack.pop()
                    value = self.stack.pop()
                    setattr(target, self.code.names[index], value)
                elif op == 0x17:  # LOAD_SUBSCR
                    key = self.stack.pop()
                    container = self.stack.pop()
                    self.stack.append(container[key])
                elif op == 0x18:  # STORE_SUBSCR
                    key = self.stack.pop()
                    container = self.stack.pop()
                    value = self.stack.pop()
                    container[key] = value
                elif op == 0x20:  # BINARY u8
                    sub = bc[self.ip]
                    self.ip += 1
                    rhs = self.stack.pop()
                    lhs = self.stack.pop()
                    self.stack.append(_BINOP[sub](lhs, rhs))
                elif op == 0x21:  # UNARY u8
                    sub = bc[self.ip]
                    self.ip += 1
                    value = self.stack.pop()
                    self.stack.append(_UNOP[sub](value))  # type: ignore[operator]
                elif op == 0x22:  # COMPARE u8
                    sub = bc[self.ip]
                    self.ip += 1
                    rhs = self.stack.pop()
                    lhs = self.stack.pop()
                    self.stack.append(_COMPARE[sub](lhs, rhs))
                elif op == 0x30:  # CALL u8
                    number = bc[self.ip]
                    self.ip += 1
                    call_args = [self.stack.pop() for _ in range(number)]
                    call_args.reverse()
                    func = self.stack.pop()
                    self.stack.append(func(*call_args))
                elif op == 0x31:  # CALL_KW u8, u8
                    nargs = bc[self.ip]
                    self.ip += 1
                    self.ip += 1  # keyword count is implicit in the dict
                    kwargs = self.stack.pop()
                    call_args = [self.stack.pop() for _ in range(nargs)]
                    call_args.reverse()
                    func = self.stack.pop()
                    self.stack.append(func(*call_args, **kwargs))
                elif op == 0x40:  # RETURN_VALUE
                    raise _Return(self.stack.pop())
                elif op == 0x50:  # JUMP_FORWARD i16
                    delta = self._delta(bc)
                    self.ip += delta
                elif op == 0x51:  # POP_JUMP_IF_FALSE i16
                    delta = self._delta(bc)
                    if not self.stack.pop():
                        self.ip += delta
                elif op == 0x52:  # POP_JUMP_IF_TRUE i16
                    delta = self._delta(bc)
                    if self.stack.pop():
                        self.ip += delta
                elif op == 0x53:  # JUMP_IF_FALSE_OR_POP i16
                    delta = self._delta(bc)
                    if not self.stack[-1]:
                        self.ip += delta
                    else:
                        self.stack.pop()
                elif op == 0x54:  # JUMP_IF_TRUE_OR_POP i16
                    delta = self._delta(bc)
                    if self.stack[-1]:
                        self.ip += delta
                    else:
                        self.stack.pop()
                elif op == 0x60:  # POP_TOP
                    self.stack.pop()
                elif op == 0x61:  # DUP_TOP
                    self.stack.append(self.stack[-1])
                elif op == 0x62:  # ROT_TWO
                    a = self.stack.pop()
                    b = self.stack.pop()
                    self.stack.append(a)
                    self.stack.append(b)
                elif op == 0x70:  # BUILD_LIST u8
                    count = bc[self.ip]
                    self.ip += 1
                    items = [self.stack.pop() for _ in range(count)]
                    items.reverse()
                    self.stack.append(items)
                elif op == 0x71:  # BUILD_TUPLE u8
                    count = bc[self.ip]
                    self.ip += 1
                    items = [self.stack.pop() for _ in range(count)]
                    items.reverse()
                    self.stack.append(tuple(items))
                elif op == 0x72:  # BUILD_DICT u8
                    count = bc[self.ip]
                    self.ip += 1
                    pairs = []
                    for _ in range(count):
                        value = self.stack.pop()
                        key = self.stack.pop()
                        pairs.append((key, value))
                    pairs.reverse()
                    self.stack.append(dict(pairs))
                elif op == 0x73:  # BUILD_SET u8
                    count = bc[self.ip]
                    self.ip += 1
                    items = [self.stack.pop() for _ in range(count)]
                    items.reverse()
                    self.stack.append(set(items))
                elif op == 0x74:  # UNPACK_SEQUENCE u8
                    count = bc[self.ip]
                    self.ip += 1
                    sequence = self.stack.pop()
                    items = list(sequence)
                    for item in reversed(items):
                        self.stack.append(item)
                else:
                    raise UnsupportedConstruct(f"unknown opcode 0x{op:02x}")
        except _Return as ret:
            return ret.args[0] if ret.args else None
        return None

    def _delta(self, bc: bytes) -> int:
        value = int.from_bytes(bc[self.ip : self.ip + 2], "big", signed=True)
        self.ip += 2
        return value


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
) -> Function:
    """Reconstruct a :class:`~core.ir.Function` from compiled tables.

    This is the factory invoked by protected modules: at import time a function
    definition is replaced with ``f = make_function(..., globals())``, binding
    the compiled body to the live module namespace.
    """
    code = CodeObject(
        name=name,
        argnames=tuple(argnames),
        vararg=vararg,
        kwarg=kwarg,
        consts=tuple(consts),
        names=tuple(names),
        bytecode=bytes(bytecode),
        local_count=local_count,
    )
    return Function(code=code, globals=module_globals, defaults=())


def run_function(function: Function, args: tuple[object, ...]) -> object:
    """Call an already-bound ``Function`` with positional arguments."""
    return _Interpreter(function).run(args, {})
