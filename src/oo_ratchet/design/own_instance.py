"""What a class's methods do with the instance they run on."""

from __future__ import annotations

import ast
from collections.abc import Iterable
from itertools import chain

from oo_ratchet.core.domain.astnames import Method

from .syntax_nodes import arguments, functions_in, of_kind, parameters, reach

type Binding = ast.Assign | ast.AnnAssign | ast.NamedExpr
type Scope = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda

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
        return named - parameters(method.args)
    if _UNBOUND.intersection(map(ast.unparse, method.decorator_list)):
        return set()
    return set(_first(method))


def handed_out(tree: ast.Module) -> list[str]:
    """Return the classes of ``tree`` with a method that uses its instance as a value.

    An instance a method stores, passes or returns can outlive the call that
    built it, and a function has no instance to store, pass or return.
    Reading an attribute or an item of it hands nothing out, nor does asking
    its type (``type``, ``isinstance``, ``issubclass``), nor reaching a
    field by name (``getattr``, ``setattr``), nor ``__new__`` returning it.
    """
    classes = of_kind(ast.walk(tree), ast.ClassDef)
    return [c.name for c in classes if any(map(_values, functions_in(c.body)))]


def _first(method: Method) -> list[str]:
    """Return the name of the first parameter of ``method``, when it has one."""
    params = [*method.args.posonlyargs, *method.args.args]
    return [p.arg for p in params[:1]]


def _bare(nodes: Iterable[ast.AST]) -> list[str]:
    """Return the name of each of ``nodes`` that is a bare name."""
    return [n.id for n in of_kind(nodes, ast.Name)]


def _built(method: Method) -> list[ast.expr]:
    """Return each target ``method`` binds to a value that builds its own class."""
    given = _first(method)
    bound = [n for n in ast.walk(method) if isinstance(n, _BINDINGS)]
    return [t for n in bound if _builds(n.value, given) for t in _targets(n)]


def _targets(node: Binding) -> list[ast.expr]:
    """Return what ``node`` binds its value to."""
    return node.targets if isinstance(node, ast.Assign) else [node.target]


def _builds(value: ast.expr | None, given: list[str]) -> bool:
    """Return whether ``value`` holds a ``__new__`` call on one of ``given``."""
    if value is None:
        return False
    calls = of_kind(ast.walk(value), ast.Call)
    news = [n for n in calls if getattr(n.func, "attr", "") == "__new__"]
    return any(ast.unparse(a) in given for n in news for a in n.args[:1])


def _results(method: Method) -> list[ast.expr]:
    """Return what ``method`` itself returns, out of any cast or condition."""
    returns = of_kind(reach(method, _SCOPES), ast.Return)
    return [r for n in returns if n.value for r in _unwrapped(n.value)]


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
    found = [n for n in of_kind(inside, ast.Name) if n.id in names]
    return [n for n in found if isinstance(n.ctx, ast.Load)]


def _spared(method: Method, inside: list[ast.AST]) -> list[ast.AST]:
    """Return the nodes in which the instance of ``method`` is no value."""
    owners = [n.value for n in inside if isinstance(n, _OWNED)]
    made = _results(method) if method.name == "__new__" else []
    return [*owners, *arguments(inside, _TYPE_READS), *_named(inside), *made]


def _named(inside: list[ast.AST]) -> list[ast.expr]:
    """Return the object of each call among ``inside`` that reaches a field by name."""
    calls = of_kind(inside, ast.Call)
    return [a for n in calls if ast.unparse(n.func) in _BY_NAME for a in n.args[:1]]


def _shadowed(nested: list[ast.AST], names: set[str]) -> list[ast.AST]:
    """Return the body nodes of each scope in ``nested`` with a parameter in ``names``.

    The defaults and decorators of such a scope run outside it.
    """
    scopes = [n for n in nested if isinstance(n, _SCOPES)]
    own = [n for n in scopes if names & parameters(n.args)]
    parts = chain.from_iterable(map(_body, own))
    return list(chain.from_iterable(map(ast.walk, parts)))


def _body(scope: Scope) -> list[ast.AST]:
    """Return the statements, or the one expression, ``scope`` runs."""
    return list(scope.body) if isinstance(scope.body, list) else [scope.body]
