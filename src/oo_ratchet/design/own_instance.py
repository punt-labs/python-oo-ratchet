"""What a class's methods do with the instance they run on."""

from __future__ import annotations

import ast

type Method = ast.FunctionDef | ast.AsyncFunctionDef
type Binding = ast.Assign | ast.AnnAssign

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_TYPE_READS = ("isinstance", "issubclass", "type")
_BY_NAME = ("getattr", "hasattr", "setattr", "object.__init__", "object.__setattr__")
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_BINDINGS = (ast.Assign, ast.AnnAssign)
_UNBOUND = {"staticmethod", "classmethod"}


def instances(method: Method) -> set[str]:
    """Return the names ``method`` gives the instance it runs on.

    The first parameter; in ``__new__``, each name bound to the result of a
    ``__new__`` call. A static or class method runs on no instance.
    """
    if method.name == "__new__":
        return set(_made(method))
    if _UNBOUND.intersection(map(ast.unparse, method.decorator_list)):
        return set()
    params = [*method.args.posonlyargs, *method.args.args]
    return {p.arg for p in params[:1]}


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
    field by name (``getattr``, ``setattr``), nor what ``__new__`` returns.
    """
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    return [c.name for c in classes if any(map(_values, _methods(c)))]


def _methods(node: ast.ClassDef) -> list[Method]:
    """Return the methods in the body of ``node``."""
    return [n for n in node.body if isinstance(n, _FUNCTIONS)]


def _made(method: Method) -> list[str]:
    """Return each name ``method`` binds to the result of a ``__new__`` call."""
    bound = [n for n in ast.walk(method) if isinstance(n, _BINDINGS)]
    made = [n for n in bound if n.value is not None and _calls_new(n.value)]
    return [t.id for n in made for t in _targets(n) if isinstance(t, ast.Name)]


def _targets(node: Binding) -> list[ast.expr]:
    """Return what ``node`` binds its value to."""
    return node.targets if isinstance(node, ast.Assign) else [node.target]


def _calls_new(node: ast.expr) -> bool:
    """Return whether ``node`` is a call of some ``__new__``."""
    callee = node.func if isinstance(node, ast.Call) else None
    return isinstance(callee, ast.Attribute) and callee.attr == "__new__"


def _returned(inside: list[ast.AST]) -> list[ast.AST]:
    """Return every node of each ``return`` among ``inside``."""
    returns = [n for n in inside if isinstance(n, ast.Return)]
    return [node for n in returns for node in ast.walk(n)]


def _values(method: Method) -> list[ast.AST]:
    """Return the reads of the instance of ``method`` that are values."""
    inside = list(ast.walk(method))
    names = instances(method)
    spared = [*_spared(method, inside), *_shadowed(inside[1:], names)]
    kept = set(map(id, spared))
    return [n for n in _reads(inside, names) if id(n) not in kept]


def _reads(inside: list[ast.AST], names: set[str]) -> list[ast.Name]:
    """Return each read of one of ``names`` among ``inside``."""
    found = [n for n in inside if isinstance(n, ast.Name) and n.id in names]
    return [n for n in found if isinstance(n.ctx, ast.Load)]


def _spared(method: Method, inside: list[ast.AST]) -> list[ast.AST]:
    """Return the nodes in which the instance of ``method`` is no value."""
    owned = (ast.Attribute, ast.Subscript)
    owners = [n.value for n in inside if isinstance(n, owned)]
    made = _returned(inside) if method.name == "__new__" else []
    return [*owners, *arguments(inside, _TYPE_READS), *_named(inside), *made]


def _named(inside: list[ast.AST]) -> list[ast.expr]:
    """Return the object of each call among ``inside`` that reaches a field by name."""
    calls = [n for n in inside if isinstance(n, ast.Call)]
    return [a for n in calls if ast.unparse(n.func) in _BY_NAME for a in n.args[:1]]


def _shadowed(nested: list[ast.AST], names: set[str]) -> list[ast.AST]:
    """Return the nodes of each scope among ``nested`` with a parameter in ``names``."""
    scopes = [n for n in nested if isinstance(n, _SCOPES)]
    own = [n for n in scopes if names.intersection(_parameters(n.args))]
    return [node for n in own for node in ast.walk(n)]


def _parameters(args: ast.arguments) -> list[str]:
    """Return the parameter names of ``args``."""
    return [n.arg for n in ast.walk(args) if isinstance(n, ast.arg)]
