"""Umbra IR: bytecode for the private VM.

The IR is a compact, stack-oriented instruction set produced by the compiler
from a function's AST and executed by the interpreter (``core.vm``) or the
native Rust runtime (``umbra_runtime``). Instructions are single-byte opcodes
with a small inline argument, so a compiled function fits in a short ``bytes``
object that can be embedded in the protected source.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Op(IntEnum):
    """Bytecode opcodes. Values are stable; changing them breaks stored code."""

    NOP = 0x00

    PUSH_CONST = 0x10  # +u16 index into consts
    LOAD_FAST = 0x11  # +u8 index into locals
    STORE_FAST = 0x12  # +u8 index into locals
    LOAD_GLOBAL = 0x13  # +u8 index into names
    STORE_GLOBAL = 0x14  # +u8 index into names
    LOAD_ATTR = 0x15  # +u8 index into names
    STORE_ATTR = 0x16  # +u8 index into names
    LOAD_SUBSCR = 0x17
    STORE_SUBSCR = 0x18

    BINARY = 0x20  # +u8 binary sub-op
    UNARY = 0x21  # +u8 unary sub-op
    COMPARE = 0x22  # +u8 compare sub-op

    CALL = 0x30  # +u8 positional arg count (pops func then args)
    CALL_KW = 0x31  # +u8 positional count, +u8 keyword count (pops dict of kwargs)

    RETURN_VALUE = 0x40

    JUMP_FORWARD = 0x50  # +i16 relative offset
    POP_JUMP_IF_FALSE = 0x51  # +i16
    POP_JUMP_IF_TRUE = 0x52  # +i16
    JUMP_IF_FALSE_OR_POP = 0x53  # +i16, keep operand when falsy (``a and b``)
    JUMP_IF_TRUE_OR_POP = 0x54  # +i16, keep operand when truthy (``a or b``)

    POP_TOP = 0x60
    DUP_TOP = 0x61
    ROT_TWO = 0x62

    BUILD_LIST = 0x70  # +u8 count
    BUILD_TUPLE = 0x71  # +u8 count
    BUILD_DICT = 0x72  # +u8 count (key/value pairs)
    BUILD_SET = 0x73  # +u8 count
    UNPACK_SEQUENCE = 0x74  # +u8 count


class BinaryOp(IntEnum):
    """Sub-operations for :data:`Op.BINARY`."""

    ADD = 0x01
    SUB = 0x02
    MULT = 0x03
    DIV = 0x04
    FLOORDIV = 0x05
    MOD = 0x06
    POW = 0x07
    BITAND = 0x08
    BITOR = 0x09
    BITXOR = 0x0A
    LSHIFT = 0x0B
    RSHIFT = 0x0C


class UnaryOp(IntEnum):
    """Sub-operations for :data:`Op.UNARY`."""

    POS = 0x01
    NEG = 0x02
    NOT = 0x03
    INVERT = 0x04


class CompareOp(IntEnum):
    """Sub-operations for :data:`Op.COMPARE`."""

    EQ = 0x01
    NOT_EQ = 0x02
    LT = 0x03
    LT_E = 0x04
    GT = 0x05
    GT_E = 0x06
    IS = 0x07
    IS_NOT = 0x08
    IN = 0x09
    NOT_IN = 0x0A


@dataclass(frozen=True)
class CodeObject:
    """A compiled function: bytecode plus its constant/name tables."""

    name: str
    argnames: tuple[str, ...]
    vararg: str | None
    kwarg: str | None
    consts: tuple[object, ...]
    names: tuple[str, ...]
    bytecode: bytes
    local_count: int


@dataclass(frozen=True)
class Function:
    """A VM callable: the compiled body plus module globals at load time.

    Instances replace original function definitions inside protected modules;
    calling one runs the bytecode through the interpreter.
    """

    code: CodeObject
    globals: dict[str, object] = field(default_factory=dict, compare=False)
    defaults: tuple[object, ...] = ()

    def __call__(self, *args: object, **kwargs: object) -> object:
        from core.vm import _Interpreter

        return _Interpreter(self).run(args, kwargs)
