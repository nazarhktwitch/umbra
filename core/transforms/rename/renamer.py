"""Scope-aware renaming of local names."""

from __future__ import annotations

import ast

from core.transforms.base import ObfuscationPass, TransformContext
from core.transforms.names import NameGenerator, collect_identifiers

_RISKY_CALLS = frozenset({"eval", "exec", "compile", "globals", "locals", "vars", "__import__"})
_LOCKED_PARAMS = frozenset({"self", "cls"})
_COMP_NODES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_MODULE_DUNDERS = frozenset({"__all__", "__version__", "__author__", "__license__", "__doc__"})


class _Scope:
    """Resolved scope: module, function, class, or comprehension."""

    def __init__(self, kind: str, parent: _Scope | None, locked: bool = False) -> None:
        self.kind = kind
        self.parent = parent
        self.locked = locked
        self.renames: dict[str, str] = {}
        self.bound: set[str] = set()
        self.funcs: dict[str, dict[str, str]] = {}
        self.skip_bind: set[str] = set()


class _Binder:
    """Collects bindings and decides which names get renamed."""

    def __init__(self, context: TransformContext) -> None:
        self.context = context
        self.root = _Scope("module", None)
        self.scope_for: dict[int, _Scope] = {}
        self.names = NameGenerator(set())
        self._guards: set[str] = set()
        self._all_exported: set[str] = set()

    def run(self, module: ast.Module) -> None:
        self._guards = set(self.context.reserved)
        self._all_exported = self._collect_all(module)
        self.names = NameGenerator(set(collect_identifiers(module)) | self._guards)
        self._prebind_module(module.body)
        self._body(module.body, self.root)

    def _prebind_module(self, statements: list[ast.stmt]) -> None:
        """Bind all module-level targets before resolving any reference.

        Renaming must be order-independent: a module-level function referenced
        by an earlier definition must already have its rename resolved.
        """
        for statement in statements:
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._bind_name(self.root, statement.name)
            elif isinstance(statement, ast.ClassDef):
                self._bind_name(self.root, statement.name, eligible=False)
            elif isinstance(statement, ast.Assign):
                for target in statement.targets:
                    self._bind_target(target, self.root)
            elif isinstance(statement, (ast.AnnAssign, ast.AugAssign)):
                if isinstance(statement.target, ast.Name):
                    self._bind_target(statement.target, self.root)
            elif isinstance(statement, (ast.For, ast.AsyncFor)):
                self._bind_target(statement.target, self.root)
                self._prebind_module(statement.body)
                self._prebind_module(statement.orelse)
            elif isinstance(statement, (ast.With, ast.AsyncWith)):
                for item in statement.items:
                    if item.optional_vars is not None:
                        self._bind_target(item.optional_vars, self.root)
                self._prebind_module(statement.body)
            elif isinstance(statement, ast.ExceptHandler):
                self._prebind_module(statement.body)
            elif isinstance(statement, (ast.If, ast.Try, ast.TryStar)):
                body = statement.body
                if body:
                    self._prebind_module(body)
                orelse = statement.orelse
                if orelse:
                    self._prebind_module(orelse)
                handlers = getattr(statement, "handlers", None)
                if handlers:
                    for handler in handlers:
                        self._prebind_module(handler.body)
                finalbody = getattr(statement, "finalbody", None)
                if finalbody:
                    self._prebind_module(finalbody)
            elif isinstance(statement, ast.Import):
                for alias in statement.names:
                    self._bind_import(self.root, alias.asname or alias.name.split(".")[0])
            elif isinstance(statement, ast.ImportFrom) and not (
                len(statement.names) == 1 and statement.names[0].name == "*"
            ):
                for alias in statement.names:
                    self._bind_import(self.root, alias.asname or alias.name)

    def _collect_all(self, module: ast.Module) -> set[str]:
        """Names listed in an ``__all__`` assignment, which must never be renamed."""
        exported: set[str] = set()
        for statement in module.body:
            if (
                isinstance(statement, ast.Assign)
                and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name)
                and statement.targets[0].id == "__all__"
            ):
                for element in ast.walk(statement.value):
                    if isinstance(element, ast.Constant) and isinstance(element.value, str):
                        exported.add(element.value)
        return exported

    def _fresh(self) -> str:
        return self.names.fresh_private()

    def _eligible(self, scope: _Scope, name: str) -> bool:
        if scope.locked:
            return False
        if scope.kind == "module":
            if name.startswith("__") or name in _MODULE_DUNDERS:
                return False
            return name not in self._guards and name not in self._all_exported
        return scope.kind in ("function", "comp")

    def _nearest_named_scope(self, scope: _Scope) -> _Scope:
        current: _Scope | None = scope
        while current is not None and current.kind == "comp":
            current = current.parent
        return current if current is not None else self.root

    def _bind_name(self, scope: _Scope, name: str, eligible: bool | None = None) -> None:
        if name in scope.skip_bind:
            return
        if name.startswith("__"):
            scope.bound.add(name)
            return
        if name in scope.bound:
            return
        scope.bound.add(name)
        decided = self._eligible(scope, name) if eligible is None else eligible
        if decided:
            new = self._fresh()
            scope.renames[name] = new
            if scope.kind == "module":
                self.context.entries[name] = new

    def _bind_target(self, target: ast.AST, scope: _Scope) -> None:
        if isinstance(target, ast.Name):
            self._bind_name(scope, target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                self._bind_target(element, scope)
        elif isinstance(target, ast.Starred):
            self._bind_target(target.value, scope)

    def _bind_import(self, scope: _Scope, name: str) -> None:
        scope.bound.add(name)

    def _bind_param(
        self,
        scope: _Scope,
        name: str,
        eligible: bool,
        param_map: dict[str, str],
    ) -> None:
        if name in scope.skip_bind:
            return
        if name in scope.bound:
            param_map[name] = scope.renames.get(name, name)
            return
        scope.bound.add(name)
        if eligible and not name.startswith("_"):
            new = self._fresh()
            scope.renames[name] = new
            param_map[name] = new
        else:
            param_map[name] = name

    def _bind_match(self, pattern: ast.AST, scope: _Scope) -> None:
        if isinstance(pattern, ast.MatchAs):
            if pattern.name:
                self._bind_name(scope, pattern.name)
            if pattern.pattern is not None:
                self._bind_match(pattern.pattern, scope)
        elif isinstance(pattern, ast.MatchStar):
            if pattern.name:
                self._bind_name(scope, pattern.name)
        elif isinstance(pattern, ast.MatchValue):
            self._process(pattern.value, scope)
        elif isinstance(pattern, ast.MatchSequence):
            for sub in pattern.patterns:
                self._bind_match(sub, scope)
        elif isinstance(pattern, ast.MatchMapping):
            for key in pattern.keys:
                if key is not None:
                    self._process(key, scope)
            for value in pattern.patterns:
                self._bind_match(value, scope)
            if pattern.rest:
                self._bind_name(scope, pattern.rest)
        elif isinstance(pattern, ast.MatchClass):
            self._process(pattern.cls, scope)
            for sub in pattern.patterns:
                self._bind_match(sub, scope)
            for sub in pattern.kwd_patterns:
                self._bind_match(sub, scope)
        elif isinstance(pattern, ast.MatchOr):
            for sub in pattern.patterns:
                self._bind_match(sub, scope)

    @staticmethod
    def _is_risky(node: ast.AST) -> bool:
        for sub in ast.walk(node):
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Name)
                and sub.func.id in _RISKY_CALLS
            ):
                return True
        return False

    def _visit_args_defaults(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef, scope: _Scope
    ) -> None:
        for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
            if arg.annotation is not None:
                self._process(arg.annotation, scope)
        if node.args.vararg is not None and node.args.vararg.annotation is not None:
            self._process(node.args.vararg.annotation, scope)
        if node.args.kwarg is not None and node.args.kwarg.annotation is not None:
            self._process(node.args.kwarg.annotation, scope)
        for default in node.args.defaults:
            self._process(default, scope)
        for kw_default in node.args.kw_defaults:
            if kw_default is not None:
                self._process(kw_default, scope)
        if node.returns is not None:
            self._process(node.returns, scope)

    def _bind_params_of(
        self,
        scope: _Scope,
        args: ast.arguments,
        nested: bool,
        param_map: dict[str, str],
    ) -> None:
        for arg in args.posonlyargs + args.args + args.kwonlyargs:
            self._bind_param(scope, arg.arg, nested and arg.arg not in _LOCKED_PARAMS, param_map)
        if args.vararg is not None:
            self._bind_param(scope, args.vararg.arg, nested, param_map)
        if args.kwarg is not None:
            self._bind_param(scope, args.kwarg.arg, nested, param_map)

    def _funcdef(self, node: ast.FunctionDef | ast.AsyncFunctionDef, scope: _Scope) -> None:
        self._bind_name(scope, node.name)
        for decorator in node.decorator_list:
            self._process(decorator, scope)
        self._visit_args_defaults(node, scope)
        if self._is_risky(node):
            self.context.warn(f"{node.name}: rename skipped - uses dynamic introspection")
            locked = _Scope("function", scope, locked=True)
            self.scope_for[id(node)] = locked
            self._body(node.body, locked)
            return
        func_scope = _Scope("function", scope)
        self.scope_for[id(node)] = func_scope
        nested = scope.kind == "function"
        param_map: dict[str, str] = {}
        self._bind_params_of(func_scope, node.args, nested, param_map)
        scope.funcs[node.name] = param_map
        self._body(node.body, func_scope)

    def _lambda(self, node: ast.Lambda, scope: _Scope) -> dict[str, str]:
        if self._is_risky(node):
            locked = _Scope("function", scope, locked=True)
            self.scope_for[id(node)] = locked
            self._process(node.body, locked)
            return {}
        for default in node.args.defaults:
            self._process(default, scope)
        for kw_default in node.args.kw_defaults:
            if kw_default is not None:
                self._process(kw_default, scope)
        func_scope = _Scope("function", scope)
        self.scope_for[id(node)] = func_scope
        nested = scope.kind == "function"
        param_map: dict[str, str] = {}
        self._bind_params_of(func_scope, node.args, nested, param_map)
        self._process(node.body, func_scope)
        return param_map

    def _classdef(self, node: ast.ClassDef, scope: _Scope) -> None:
        self._bind_name(scope, node.name, eligible=False)
        for decorator in node.decorator_list:
            self._process(decorator, scope)
        for base in node.bases:
            self._process(base, scope)
        for keyword in node.keywords:
            self._process(keyword.value, scope)
        class_scope = _Scope("class", scope)
        self.scope_for[id(node)] = class_scope
        self._body(node.body, class_scope)

    def _comp(
        self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp, scope: _Scope
    ) -> None:
        comp_scope = _Scope("comp", scope)
        self.scope_for[id(node)] = comp_scope
        for generator in node.generators:
            self._process(generator.iter, scope)
        for generator in node.generators:
            self._bind_target(generator.target, comp_scope)
            for condition in generator.ifs:
                self._process(condition, comp_scope)
        if isinstance(node, ast.DictComp):
            self._process(node.key, comp_scope)
            self._process(node.value, comp_scope)
        else:
            self._process(node.elt, comp_scope)

    def _body(self, statements: list[ast.stmt], scope: _Scope) -> None:
        for statement in statements:
            self._process(statement, scope)

    def _process(self, node: ast.AST, scope: _Scope) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self._funcdef(node, scope)
        elif isinstance(node, ast.ClassDef):
            self._classdef(node, scope)
        elif isinstance(node, ast.Lambda):
            self._lambda(node, scope)
        elif isinstance(node, _COMP_NODES):
            self._comp(node, scope)
        elif isinstance(node, ast.NamedExpr):
            self._bind_target(node.target, self._nearest_named_scope(scope))
            self._process(node.value, scope)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                self._bind_target(target, scope)
            if (
                len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Lambda)
            ):
                scope.funcs[node.targets[0].id] = self._lambda(node.value, scope)
            else:
                self._process(node.value, scope)
        elif isinstance(node, ast.AnnAssign):
            self._bind_target(node.target, scope)
            if node.value is not None:
                self._process(node.value, scope)
            self._process(node.annotation, scope)
        elif isinstance(node, ast.AugAssign):
            if isinstance(node.target, ast.Name):
                self._bind_target(node.target, scope)
            else:
                self._process(node.target, scope)
            self._process(node.value, scope)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            self._bind_target(node.target, scope)
            self._process(node.iter, scope)
            self._body(node.body, scope)
            self._body(node.orelse, scope)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                self._process(item.context_expr, scope)
                if item.optional_vars is not None:
                    self._bind_target(item.optional_vars, scope)
            self._body(node.body, scope)
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                self._bind_target(ast.Name(id=node.name, ctx=ast.Store()), scope)
            if node.type is not None:
                self._process(node.type, scope)
            self._body(node.body, scope)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            scope.skip_bind.update(node.names)
        elif isinstance(node, ast.Match):
            self._process(node.subject, scope)
            for case in node.cases:
                self._bind_match(case.pattern, scope)
                if case.guard is not None:
                    self._process(case.guard, scope)
                self._body(case.body, scope)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                self._bind_import(scope, alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if not (len(node.names) == 1 and node.names[0].name == "*"):
                for alias in node.names:
                    self._bind_import(scope, alias.asname or alias.name)
        else:
            for child in ast.iter_child_nodes(node):
                self._process(child, scope)


class _Rewriter(ast.NodeTransformer):
    """Rewrites name references and keyword calls against resolved renames."""

    def __init__(self, root: _Scope, scope_for: dict[int, _Scope]) -> None:
        self.root = root
        self.scope_for = scope_for
        self.stack: list[_Scope] = [root]

    def _resolve(self, name: str) -> str | None:
        for scope in reversed(self.stack):
            if name in scope.renames:
                return scope.renames[name]
            if name in scope.bound:
                return None
        return None

    def _find_binding_scope(self, name: str) -> _Scope | None:
        for scope in reversed(self.stack):
            if name in scope.renames or name in scope.bound:
                return scope
        return None

    def _rename_params(self, args: ast.arguments, scope: _Scope) -> None:
        all_args = list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)
        if args.vararg is not None:
            all_args.append(args.vararg)
        if args.kwarg is not None:
            all_args.append(args.kwarg)
        for arg in all_args:
            new = scope.renames.get(arg.arg)
            if new is not None:
                arg.arg = new

    def _visit_args_defaults(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
            if arg.annotation is not None:
                self.visit(arg.annotation)
        if node.args.vararg is not None and node.args.vararg.annotation is not None:
            self.visit(node.args.vararg.annotation)
        if node.args.kwarg is not None and node.args.kwarg.annotation is not None:
            self.visit(node.args.kwarg.annotation)
        for default in node.args.defaults:
            self.visit(default)
        for kw_default in node.args.kw_defaults:
            if kw_default is not None:
                self.visit(kw_default)
        if node.returns is not None:
            self.visit(node.returns)

    def visit_Name(self, node: ast.Name) -> ast.Name:
        new = self._resolve(node.id)
        if new is not None:
            node.id = new
        return node

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.AST:
        new = self._resolve(node.name)
        if new is not None:
            node.name = new
        for decorator in node.decorator_list:
            self.visit(decorator)
        self._visit_args_defaults(node)
        scope = self.scope_for.get(id(node))
        if scope is None:
            for statement in node.body:
                self.visit(statement)
            return node
        self.stack.append(scope)
        self._rename_params(node.args, scope)
        for statement in node.body:
            self.visit(statement)
        self.stack.pop()
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        return self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        return self._visit_function(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        new = self._resolve(node.name)
        if new is not None:
            node.name = new
        for decorator in node.decorator_list:
            self.visit(decorator)
        for base in node.bases:
            self.visit(base)
        for keyword in node.keywords:
            self.visit(keyword.value)
        scope = self.scope_for.get(id(node))
        if scope is None:
            for statement in node.body:
                self.visit(statement)
            return node
        self.stack.append(scope)
        for statement in node.body:
            self.visit(statement)
        self.stack.pop()
        return node

    def visit_Lambda(self, node: ast.Lambda) -> ast.AST:
        for default in node.args.defaults:
            self.visit(default)
        for kw_default in node.args.kw_defaults:
            if kw_default is not None:
                self.visit(kw_default)
        scope = self.scope_for.get(id(node))
        if scope is None:
            self.generic_visit(node)
            return node
        self.stack.append(scope)
        self._rename_params(node.args, scope)
        self.visit(node.body)
        self.stack.pop()
        return node

    def visit_ListComp(self, node: ast.ListComp) -> ast.AST:
        return self._visit_elt_comp(node, node.elt)

    def visit_SetComp(self, node: ast.SetComp) -> ast.AST:
        return self._visit_elt_comp(node, node.elt)

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> ast.AST:
        return self._visit_elt_comp(node, node.elt)

    def visit_DictComp(self, node: ast.DictComp) -> ast.AST:
        return self._visit_dict_comp(node)

    def _visit_elt_comp(
        self,
        node: ast.ListComp | ast.SetComp | ast.GeneratorExp,
        element: ast.expr,
    ) -> ast.AST:
        for generator in node.generators:
            self.visit(generator.iter)
        scope = self.scope_for.get(id(node))
        if scope is None:
            for generator in node.generators:
                self.visit(generator.target)
                for condition in generator.ifs:
                    self.visit(condition)
            self.visit(element)
            return node
        self.stack.append(scope)
        for generator in node.generators:
            self.visit(generator.target)
            for condition in generator.ifs:
                self.visit(condition)
        self.visit(element)
        self.stack.pop()
        return node

    def _visit_dict_comp(self, node: ast.DictComp) -> ast.AST:
        for generator in node.generators:
            self.visit(generator.iter)
        scope = self.scope_for.get(id(node))
        if scope is None:
            for generator in node.generators:
                self.visit(generator.target)
                for condition in generator.ifs:
                    self.visit(condition)
            self.visit(node.key)
            self.visit(node.value)
            return node
        self.stack.append(scope)
        for generator in node.generators:
            self.visit(generator.target)
            for condition in generator.ifs:
                self.visit(condition)
        self.visit(node.key)
        self.visit(node.value)
        self.stack.pop()
        return node

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> ast.AST:
        if node.name:
            new = self._resolve(node.name)
            if new is not None:
                node.name = new
        return self.generic_visit(node)

    def visit_MatchAs(self, node: ast.MatchAs) -> ast.AST:
        if node.name:
            new = self._resolve(node.name)
            if new is not None:
                node.name = new
        return self.generic_visit(node)

    def visit_MatchStar(self, node: ast.MatchStar) -> ast.AST:
        if node.name:
            new = self._resolve(node.name)
            if new is not None:
                node.name = new
        return self.generic_visit(node)

    def visit_MatchMapping(self, node: ast.MatchMapping) -> ast.AST:
        if node.rest:
            new = self._resolve(node.rest)
            if new is not None:
                node.rest = new
        return self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> ast.AST:
        original = node.func.id if isinstance(node.func, ast.Name) else None
        self.generic_visit(node)
        if original is not None:
            binding = self._find_binding_scope(original)
            if binding is not None:
                param_map = binding.funcs.get(original)
                if param_map:
                    for keyword in node.keywords:
                        if keyword.arg is not None and keyword.arg in param_map:
                            keyword.arg = param_map[keyword.arg]
        return node


class RenamePass(ObfuscationPass):
    """Rename local names, parameters, and module-level functions.

    Module-level functions (including ``main``) are renamed along with local
    names and parameters. Classes, module-level attributes, dunder methods,
    underscore-prefixed names, and introspection-heavy functions are left
    untouched: class names are observable through name mangling, ``__name__``,
    ``__qualname__``, and the MRO.
    """

    name = "rename"

    def transform(self, module: ast.Module, context: TransformContext) -> None:
        binder = _Binder(context)
        binder.run(module)
        _Rewriter(binder.root, binder.scope_for).visit(module)
