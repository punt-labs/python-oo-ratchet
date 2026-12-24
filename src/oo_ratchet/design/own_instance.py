"""What a class's methods do with the instance they run on."""

from __future__ import annotations

import ast
from collections.abc import Iterable

type Method = ast.FunctionDef | ast.AsyncFunctionDef
type Binding = ast.Assign | ast.AnnAssign | ast.NamedExpr
type Scope = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_BINDINGS = (ast.Assign, ast.AnnAssign, ast.NamedExpr)
_TYPE_READS = ("isinstance", "issubclass", "type")
_BY_NAME = ("getattr", "hasattr", "setattr", "object.__init__", "object.__setattr__")
_CASTS = ("cast", "typing.cast")
_OWNED = (ast.Attribute, ast.Subscript)
_UNBOUND = {"staticmethod", "classmethod"}


def instances(method: Method) -> set[str]:
    """Return the names ``method`` gives the instance it runs on.

    The first parameter. In ``__new__``, each name bound to a value that
    holds a ``__new__`` call on the class it was given, and each bare name it
    returns that is no parameter: an argument handed back is not the
    instance. A static or class method runs on no instance.
    """
    if method.name == "__new__":
        named = {*_bare(_built(method)), *_bare(_results(method))}
        return named.difference(_parameters(method.args))
    if _UNBOUND.intersection(map(ast.unparse, method.decorator_list)):
        return set()
    return set(_first(method))


def arguments(inside: list[ast.AST], callees: tuple[str, ...]) -> list[ast.expr]:
    """Return the arguments of each call among ``inside`` of one of ``callees``."""
    calls = [n for n in inside if isinstance(n, ast.Call)]
    return [a for n in calls if ast.unparse(n.func) in callees for a in n.args]


def handed_out(tree: ast.Module) -> list[str]:
    """Return the classes of ``tree`` with a method that uses its instance as a value.

    An instance a method stores, passes or returns can outlive the call that
    built it, and a function has no instance to store, pass or return.
    Reading an attribute or an item of it hands nothing out, nor does asking
    its type (``type``, ``isinstance``, ``issubclass``), nor reaching a
    field by name (``getattr``, ``setattr``), nor ``__new__`` returning it.
    """
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    return [c.name for c in classes if any(map(_values, _methods(c)))]


def _methods(node: ast.ClassDef) -> list[Method]:
    """Return the methods in the body of ``node``."""
    return [n for n in node.body if isinstance(n, _FUNCTIONS)]


def _first(method: Method) -> list[str]:
    """Return the name of the first parameter of ``method``, when it has one."""
    params = [*method.args.posonlyargs, *method.args.args]
    return [p.arg for p in params[:1]]


def _bare(nodes: Iterable[ast.AST]) -> list[str]:
    """Return the name of each of ``nodes`` that is a bare name."""
    return [n.id for n in nodes if isinstance(n, ast.Name)]


def _built(method: Method) -> list[ast.expr]:
    """Return each target ``method`` binds to a value that builds its own class."""
    given = _first(method)
    bound = [n for n in ast.walk(method) if isinstance(n, _BINDINGS)]
    made = [n for n in bound if n.value is not None and _builds(n.value, given)]
    return [t for n in made for t in _targets(n)]


def _targets(node: Binding) -> list[ast.expr]:
    """Return what ``node`` binds its value to."""
    return node.targets if isinstance(node, ast.Assign) else [node.target]


def _builds(value: ast.expr, given: list[str]) -> bool:
    """Return whether ``value`` holds a ``__new__`` call on one of ``given``."""
    calls = [n for n in ast.walk(value) if isinstance(n, ast.Call)]
    callees = [(n, n.func) for n in calls if isinstance(n.func, ast.Attribute)]
    news = [n for n, callee in callees if callee.attr == "__new__"]
    return any(ast.unparse(a) in given for n in news for a in n.args[:1])


def _results(method: Method) -> list[ast.expr]:
    """Return what ``method`` itself returns, out of any cast or condition."""
    inside = list(ast.walk(method))
    nested = set(map(id, _inner(inside[1:])))
    returns = [n for n in inside if isinstance(n, ast.Return)]
    own = [n.value for n in returns if id(n) not in nested and n.value]
    return [result for value in own for result in _unwrapped(value)]


def _inner(nested: list[ast.AST]) -> list[ast.AST]:
    """Return every node of each function or lambda among ``nested``."""
    scopes = [n for n in nested if isinstance(n, _SCOPES)]
    return [node for n in scopes for node in ast.walk(n)]


def _unwrapped(value: ast.expr) -> list[ast.expr]:
    """Return the values ``value`` stands for: a branch, a cast or a binding."""
    if isinstance(value, ast.IfExp):
        return [*_unwrapped(value.body), *_unwrapped(value.orelse)]
    if isinstance(value, ast.NamedExpr):
        return _unwrapped(value.value)
    if isinstance(value, ast.Call) and ast.unparse(value.func) in _CASTS:
        return [r for a in value.args[1:] for r in _unwrapped(a)]
    return [value]


def _values(method: Method) -> list[ast.AST]:
    """Return where ``method`` uses its instance as a value.

    Each read of it that is a value, and each field or item a newly built
    instance is stored into without a name.
    """
    inside = list(ast.walk(method))
    names = instances(method)
    spared = [*_spared(method, inside), *_shadowed(inside[1:], names)]
    kept = set(map(id, spared))
    stored = [t for t in _built(method) if isinstance(t, _OWNED)]
    return [*stored, *[n for n in _reads(inside, names) if id(n) not in kept]]


def _reads(inside: list[ast.AST], names: set[str]) -> list[ast.Name]:
    """Return each read of one of ``names`` among ``inside``."""
    found = [n for n in inside if isinstance(n, ast.Name) and n.id in names]
    return [n for n in found if isinstance(n.ctx, ast.Load)]


def _spared(method: Method, inside: list[ast.AST]) -> list[ast.AST]:
    """Return the nodes in which the instance of ``method`` is no value."""
    owners = [n.value for n in inside if isinstance(n, _OWNED)]
    made = _results(method) if method.name == "__new__" else []
    return [*owners, *arguments(inside, _TYPE_READS), *_named(inside), *made]


def _named(inside: list[ast.AST]) -> list[ast.expr]:
    """Return the object of each call among ``inside`` that reaches a field by name."""
    calls = [n for n in inside if isinstance(n, ast.Call)]
    return [a for n in calls if ast.unparse(n.func) in _BY_NAME for a in n.args[:1]]


def _shadowed(nested: list[ast.AST], names: set[str]) -> list[ast.AST]:
    """Return the body nodes of each scope in ``nested`` with a parameter in ``names``.

    The defaults and decorators of such a scope run outside it.
    """
    scopes = [n for n in nested if isinstance(n, _SCOPES)]
    own = [n for n in scopes if names.intersection(_parameters(n.args))]
    return [node for n in own for part in _body(n) for node in ast.walk(part)]


def _body(scope: Scope) -> list[ast.AST]:
    """Return the statements, or the one expression, ``scope`` runs."""
    return list(scope.body) if isinstance(scope.body, list) else [scope.body]


def _parameters(args: ast.arguments) -> list[str]:
    """Return the parameter names of ``args``."""
    return [n.arg for n in ast.walk(args) if isinstance(n, ast.arg)]
