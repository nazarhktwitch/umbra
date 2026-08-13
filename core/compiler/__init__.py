"""Compiler: function AST -> Umbra bytecode.

``compile_function`` lowers a single ``FunctionDef`` to a
:class:`~core.ir.CodeObject`. Unsupported constructs raise
:class:`UnsupportedConstruct` so the VM pass can gracefully fall back instead
of producing a broken build. The supported subset covers common numeric,
string, container, control-flow, and call patterns; anything exotic downgrades.
"""

from __future__ import annotations

import ast

from core.ir import (
    BinaryOp,
    CodeObject,
    CompareOp,
    Op,
    UnaryOp,
)

_BINARY: dict[type[ast.operator], BinaryOp] = {
    ast.Add: BinaryOp.ADD,
    ast.Sub: BinaryOp.SUB,
    ast.Mult: BinaryOp.MULT,
    ast.Div: BinaryOp.DIV,
    ast.FloorDiv: BinaryOp.FLOORDIV,
    ast.Mod: BinaryOp.MOD,
    ast.Pow: BinaryOp.POW,
    ast.BitAnd: BinaryOp.BITAND,
    ast.BitOr: BinaryOp.BITOR,
    ast.BitXor: BinaryOp.BITXOR,
    ast.LShift: BinaryOp.LSHIFT,
    ast.RShift: BinaryOp.RSHIFT,
}

_UNARY: dict[type[ast.unaryop], UnaryOp] = {
    ast.UAdd: UnaryOp.POS,
    ast.USub: UnaryOp.NEG,
    ast.Not: UnaryOp.NOT,
    ast.Invert: UnaryOp.INVERT,
}

_COMPARE: dict[type[ast.cmpop], CompareOp] = {
    ast.Eq: CompareOp.EQ,
    ast.NotEq: CompareOp.NOT_EQ,
    ast.Lt: CompareOp.LT,
    ast.LtE: CompareOp.LT_E,
    ast.Gt: CompareOp.GT,
    ast.GtE: CompareOp.GT_E,
    ast.Is: CompareOp.IS,
    ast.IsNot: CompareOp.IS_NOT,
    ast.In: CompareOp.IN,
    ast.NotIn: CompareOp.NOT_IN,
}

_OPERAND_WIDTH = 0xFFFF


class UnsupportedConstruct(NotImplementedError):
    """Raised when the compiler cannot safely lower a construct."""


class _Code:
    """Mutable bytecode builder with label/patch resolution.

    Jumps encode a signed 16-bit delta relative to the instruction that
    follows the jump (three bytes past the opcode), matching the interpreter.
    """

    def __init__(self, consts: list[object], names: list[str]) -> None:
        self.consts = consts
        self.names = names
        self.buffer = bytearray()
        self._labels: dict[int, int] = {}
        self._patches: list[tuple[int, int]] = []
        self._counter = 0

    def op(self, opcode: Op) -> None:
        self.buffer.append(opcode)

    def arg(self, value: int) -> None:
        if not 0 <= value <= 0xFF:
            raise UnsupportedConstruct("operand out of range")
        self.buffer.append(value)

    def const(self, value: object) -> int:
        for index, existing in enumerate(self.consts):
            if type(existing) is type(value) and existing == value:
                return index
        self.consts.append(value)
        return len(self.consts) - 1

    def name(self, value: str) -> int:
        if value in self.names:
            return self.names.index(value)
        if len(self.names) > 0xFF:
            raise UnsupportedConstruct("too many names")
        self.names.append(value)
        return len(self.names) - 1

    def new_label(self) -> int:
        label_id = self._counter
        self._counter += 1
        self._labels[label_id] = -1
        return label_id

    def mark(self, label_id: int) -> None:
        self._labels[label_id] = len(self.buffer)

    def jump(self, opcode: Op, label_id: int) -> None:
        self.buffer.append(opcode)
        self._patches.append((len(self.buffer), label_id))
        self.buffer.extend(b"\x00\x00")

    def push_const(self, index: int) -> None:
        if not 0 <= index <= _OPERAND_WIDTH:
            raise UnsupportedConstruct("constant index out of range")
        self.buffer.append(Op.PUSH_CONST)
        self.buffer.extend(index.to_bytes(2, "big"))

    def patch(self) -> bytes:
        for position, label_id in self._patches:
            target = self._labels[label_id]
            if target < 0:
                raise UnsupportedConstruct("unresolved label")
            delta = target - (position + 2)
            if not -32768 <= delta <= 32767:
                raise UnsupportedConstruct("jump out of range")
            self.buffer[position : position + 2] = delta.to_bytes(2, "big", signed=True)
        return bytes(self.buffer)


class _Compiler:
    def __init__(self, node: ast.FunctionDef) -> None:
        self.node = node
        self.consts: list[object] = []
        self.names: list[str] = []
        self.local_index: dict[str, int] = {}
        self.globals: set[str] = set()
        self.code = _Code(self.consts, self.names)

    def _prepare_locals(self) -> None:
        args = self.node.args
        names: list[str] = []
        names.extend(a.arg for a in args.posonlyargs + args.args)
        if args.vararg is not None:
            names.append(args.vararg.arg)
        if args.kwarg is not None:
            names.append(args.kwarg.arg)
        for index, name in enumerate(names):
            self.local_index[name] = index
        for statement in ast.walk(self.node):
            if isinstance(statement, ast.Global):
                self.globals.update(statement.names)
            elif (
                isinstance(statement, ast.Name)
                and isinstance(statement.ctx, ast.Store)
                and statement.id not in self.local_index
                and statement.id not in self.globals
            ):
                self.local_index[statement.id] = len(self.local_index)
        if len(self.local_index) > 0xFF:
            raise UnsupportedConstruct("too many locals")

    def _load(self, name: str) -> None:
        if name in self.local_index:
            self.code.op(Op.LOAD_FAST)
            self.code.arg(self.local_index[name])
        else:
            self.code.op(Op.LOAD_GLOBAL)
            self.code.arg(self.code.name(name))

    def _store(self, name: str) -> None:
        if name in self.local_index:
            self.code.op(Op.STORE_FAST)
            self.code.arg(self.local_index[name])
        else:
            self.code.op(Op.STORE_GLOBAL)
            self.code.arg(self.code.name(name))

    def _const(self, value: object) -> None:
        self.code.push_const(self.code.const(value))

    def _fresh_temp(self, prefix: str) -> str:
        index = 0
        while True:
            candidate = f"{prefix}{index}"
            if candidate not in self.local_index:
                return candidate
            index += 1

    # --- statements -----------------------------------------------------

    def _statements(self, body: list[ast.stmt]) -> None:
        for statement in body:
            if isinstance(statement, ast.Pass):
                continue
            if isinstance(statement, ast.Global):
                continue
            self._statement(statement)

    def _statement(self, node: ast.stmt) -> None:
        method = getattr(self, f"_st_{type(node).__name__}", None)
        if method is None:
            raise UnsupportedConstruct(f"statement {type(node).__name__}")
        method(node)

    def _st_Expr(self, node: ast.Expr) -> None:
        self._expr(node.value)
        self.code.op(Op.POP_TOP)

    def _st_Return(self, node: ast.Return) -> None:
        if node.value is None:
            self._const(None)
        else:
            self._expr(node.value)
        self.code.op(Op.RETURN_VALUE)

    def _st_Assign(self, node: ast.Assign) -> None:
        if len(node.targets) != 1:
            raise UnsupportedConstruct("multiple assignment targets")
        self._expr(node.value)
        self._store_target(node.targets[0])

    def _st_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is None:
            return
        self._expr(node.value)
        self._store_target(node.target)

    def _st_AugAssign(self, node: ast.AugAssign) -> None:
        op = _BINARY.get(type(node.op))
        if op is None:
            raise UnsupportedConstruct("augmented assignment operator")
        if isinstance(node.target, ast.Name):
            self._load(node.target.id)
            self._expr(node.value)
            self.code.op(Op.BINARY)
            self.code.arg(op)
            self._store(node.target.id)
        elif isinstance(node.target, ast.Attribute):
            self._expr(node.target.value)
            self.code.op(Op.DUP_TOP)
            attr = self.code.name(node.target.attr)
            self.code.op(Op.LOAD_ATTR)
            self.code.arg(attr)
            self._expr(node.value)
            self.code.op(Op.BINARY)
            self.code.arg(op)
            self.code.op(Op.STORE_ATTR)
            self.code.arg(attr)
        else:
            raise UnsupportedConstruct("augmented assignment target")

    def _st_If(self, node: ast.If) -> None:
        self._expr(node.test)
        else_label = self.code.new_label()
        self.code.jump(Op.POP_JUMP_IF_FALSE, else_label)
        self._statements(node.body)
        if node.orelse:
            end_label = self.code.new_label()
            self.code.jump(Op.JUMP_FORWARD, end_label)
            self.code.mark(else_label)
            self._statements(node.orelse)
            self.code.mark(end_label)
        else:
            self.code.mark(else_label)

    def _st_While(self, node: ast.While) -> None:
        start_label = self.code.new_label()
        end_label = self.code.new_label()
        self.code.mark(start_label)
        self._expr(node.test)
        self.code.jump(Op.POP_JUMP_IF_FALSE, end_label)
        self._statements(node.body)
        self.code.jump(Op.JUMP_FORWARD, start_label)
        self.code.mark(end_label)
        if node.orelse:
            self._statements(node.orelse)

    def _st_For(self, node: ast.For) -> None:
        if not isinstance(node.target, ast.Name):
            raise UnsupportedConstruct("for target")
        tmp_iter = self._fresh_temp("__it")
        tmp_idx = self._fresh_temp("__i")
        tmp_sz = self._fresh_temp("__n")
        for tmp in (tmp_iter, tmp_idx, tmp_sz):
            self.local_index[tmp] = len(self.local_index)
        if len(self.local_index) > 0xFF:
            raise UnsupportedConstruct("too many locals")
        # __it = list(iterable); a snapshot so mutation during iteration is benign
        self._load("list")
        self._expr(node.iter)
        self.code.op(Op.CALL)
        self.code.arg(1)
        self._store(tmp_iter)
        # __n = len(__it); __i = 0
        self._load("len")
        self._load(tmp_iter)
        self.code.op(Op.CALL)
        self.code.arg(1)
        self._store(tmp_sz)
        self._const(0)
        self._store(tmp_idx)
        # while __i < __n: target = __it[__i]; <body>; __i += 1
        start_label = self.code.new_label()
        done_label = self.code.new_label()
        self.code.mark(start_label)
        self._load(tmp_idx)
        self._load(tmp_sz)
        self.code.op(Op.COMPARE)
        self.code.arg(CompareOp.LT)
        self.code.jump(Op.POP_JUMP_IF_FALSE, done_label)
        self._load(tmp_iter)
        self._load(tmp_idx)
        self.code.op(Op.LOAD_SUBSCR)
        self._store(node.target.id)
        self._statements(node.body)
        self._load(tmp_idx)
        self._const(1)
        self.code.op(Op.BINARY)
        self.code.arg(BinaryOp.ADD)
        self._store(tmp_idx)
        self.code.jump(Op.JUMP_FORWARD, start_label)
        self.code.mark(done_label)
        if node.orelse:
            self._statements(node.orelse)

    def _store_target(self, target: ast.expr) -> None:
        if isinstance(target, ast.Name):
            self._store(target.id)
        elif isinstance(target, ast.Attribute):
            self._expr(target.value)
            attr = self.code.name(target.attr)
            self.code.op(Op.STORE_ATTR)
            self.code.arg(attr)
        elif isinstance(target, ast.Subscript):
            self._expr(target.value)
            self._expr(target.slice)
            self.code.op(Op.STORE_SUBSCR)
        elif isinstance(target, (ast.Tuple, ast.List)):
            if any(isinstance(el, ast.Starred) for el in target.elts):
                raise UnsupportedConstruct("starred unpacking target")
            self.code.op(Op.UNPACK_SEQUENCE)
            self.code.arg(len(target.elts))
            for element in target.elts:
                self._store_target(element)
        else:
            raise UnsupportedConstruct("assignment target")

    # --- expressions ----------------------------------------------------

    def _expr(self, node: ast.expr) -> None:
        method = getattr(self, f"_ex_{type(node).__name__}", None)
        if method is None:
            raise UnsupportedConstruct(f"expression {type(node).__name__}")
        method(node)

    def _ex_Constant(self, node: ast.Constant) -> None:
        value = node.value
        if isinstance(value, (int, str, float, bool, bytes)) or value is None:
            self._const(value)
        else:
            raise UnsupportedConstruct(f"constant {type(value).__name__}")

    def _ex_Name(self, node: ast.Name) -> None:
        self._load(node.id)

    def _ex_BinOp(self, node: ast.BinOp) -> None:
        op = _BINARY.get(type(node.op))
        if op is None:
            raise UnsupportedConstruct("binary operator")
        self._expr(node.left)
        self._expr(node.right)
        self.code.op(Op.BINARY)
        self.code.arg(op)

    def _ex_UnaryOp(self, node: ast.UnaryOp) -> None:
        op = _UNARY.get(type(node.op))
        if op is None:
            raise UnsupportedConstruct("unary operator")
        self._expr(node.operand)
        self.code.op(Op.UNARY)
        self.code.arg(op)

    def _ex_BoolOp(self, node: ast.BoolOp) -> None:
        is_and = isinstance(node.op, ast.And)
        end_label = self.code.new_label()
        values = node.values
        for index, value in enumerate(values):
            self._expr(value)
            if index < len(values) - 1:
                if is_and:
                    self.code.jump(Op.JUMP_IF_FALSE_OR_POP, end_label)
                else:
                    self.code.jump(Op.JUMP_IF_TRUE_OR_POP, end_label)
        self.code.mark(end_label)

    def _ex_Compare(self, node: ast.Compare) -> None:
        if len(node.ops) != 1:
            raise UnsupportedConstruct("chained comparison")
        op = _COMPARE.get(type(node.ops[0]))
        if op is None:
            raise UnsupportedConstruct("compare operator")
        self._expr(node.left)
        self._expr(node.comparators[0])
        self.code.op(Op.COMPARE)
        self.code.arg(op)

    def _ex_IfExp(self, node: ast.IfExp) -> None:
        self._expr(node.test)
        else_label = self.code.new_label()
        self.code.jump(Op.POP_JUMP_IF_FALSE, else_label)
        self._expr(node.body)
        end_label = self.code.new_label()
        self.code.jump(Op.JUMP_FORWARD, end_label)
        self.code.mark(else_label)
        self._expr(node.orelse)
        self.code.mark(end_label)

    def _ex_Call(self, node: ast.Call) -> None:
        if any(keyword.arg is None for keyword in node.keywords):
            raise UnsupportedConstruct("**kwargs call")
        self._expr(node.func)
        for arg in node.args:
            self._expr(arg)
        if node.keywords:
            for keyword in node.keywords:
                assert keyword.arg is not None
                self._const(keyword.arg)
                self._expr(keyword.value)
            self.code.op(Op.BUILD_DICT)
            self.code.arg(len(node.keywords))
            self.code.op(Op.CALL_KW)
            self.code.arg(len(node.args))
            self.code.arg(len(node.keywords))
        else:
            self.code.op(Op.CALL)
            self.code.arg(len(node.args))

    def _ex_Attribute(self, node: ast.Attribute) -> None:
        self._expr(node.value)
        attr = self.code.name(node.attr)
        self.code.op(Op.LOAD_ATTR)
        self.code.arg(attr)

    def _ex_Subscript(self, node: ast.Subscript) -> None:
        if isinstance(node.slice, ast.Slice):
            raise UnsupportedConstruct("slice subscript")
        self._expr(node.value)
        self._expr(node.slice)
        self.code.op(Op.LOAD_SUBSCR)

    def _build_sequence(self, node: ast.List | ast.Tuple, opcode: Op) -> None:
        for element in node.elts:
            self._expr(element)
        self.code.op(opcode)
        self.code.arg(len(node.elts))

    def _ex_List(self, node: ast.List) -> None:
        self._build_sequence(node, Op.BUILD_LIST)

    def _ex_Tuple(self, node: ast.Tuple) -> None:
        self._build_sequence(node, Op.BUILD_TUPLE)

    def _ex_Set(self, node: ast.Set) -> None:
        for element in node.elts:
            self._expr(element)
        self.code.op(Op.BUILD_SET)
        self.code.arg(len(node.elts))

    def _ex_Dict(self, node: ast.Dict) -> None:
        if any(key is None for key in node.keys):
            raise UnsupportedConstruct("dict unpacking")
        for key, value in zip(node.keys, node.values, strict=True):
            self._expr(key)  # type: ignore[arg-type]
            self._expr(value)
        self.code.op(Op.BUILD_DICT)
        self.code.arg(len(node.values))


def compile_function(node: ast.FunctionDef) -> CodeObject:
    """Compile a function body into a :class:`~core.ir.CodeObject`."""
    if isinstance(node, ast.AsyncFunctionDef):
        raise UnsupportedConstruct("async function")
    if node.decorator_list:
        raise UnsupportedConstruct("decorated function")
    args = node.args
    if args.posonlyargs or args.kwonlyargs or args.kw_defaults or any(args.defaults):
        raise UnsupportedConstruct("posonly/kwonly/default arguments")

    compiler = _Compiler(node)
    compiler._prepare_locals()
    compiler._statements(node.body)
    compiler._const(None)
    compiler.code.op(Op.RETURN_VALUE)
    bytecode = compiler.code.patch()
    return CodeObject(
        name=node.name,
        argnames=tuple(a.arg for a in node.args.posonlyargs + node.args.args),
        vararg=node.args.vararg.arg if node.args.vararg is not None else None,
        kwarg=node.args.kwarg.arg if node.args.kwarg is not None else None,
        consts=tuple(compiler.consts),
        names=tuple(compiler.names),
        bytecode=bytecode,
        local_count=len(compiler.local_index),
    )
