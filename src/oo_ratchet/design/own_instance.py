"""What a class's methods do with the instance they run on."""

from __future__ import annotations

import ast

type Method = ast.FunctionDef | ast.AsyncFunctionDef

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_TYPE_READS = ("isinstance", "issubclass", "type")
_UNBOUND = {"staticmethod", "classmethod"}


def instance(method: Method) -> str:
    """Return the name ``method`` gives the instance it runs on, else empty.

    The first parameter; in ``__new__``, the name it returns. A static or
    class method runs on no instance.
    """
    if method.name == "__new__":
        return next(iter(_returned_names(method)), "")
    if _UNBOUND.intersection(map(ast.unparse, method.decorator_list)):
        return ""
    params = [*method.args.posonlyargs, *method.args.args]
    return params[0].arg if params else ""


def arguments(inside: list[ast.AST], callees: tuple[str, ...]) -> list[ast.expr]:
    """Return the arguments of each call among ``inside`` of one of ``callees``."""
    calls = [n for n in inside if isinstance(n, ast.Call)]
    return [a for n in calls if ast.unparse(n.func) in callees for a in n.args]


def handed_out(tree: ast.Module) -> list[str]:
    """Return the classes of ``tree`` with a method that uses its instance as a value.

    An instance a method stores, passes or returns can outlive the call that
    built it, and a function has no instance to store, pass or return.
    Reading an attribute of it hands nothing out, nor does asking its type
    (``type``, ``isinstance``, ``issubclass``), nor ``return self`` in
    ``__new__``.
    """
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    return [c.name for c in classes if any(map(_values, _methods(c)))]


def _methods(node: ast.ClassDef) -> list[Method]:
    """Return the methods in the body of ``node``."""
    return [n for n in node.body if isinstance(n, _FUNCTIONS)]


def _returned(inside: list[ast.AST]) -> list[ast.expr | None]:
    """Return the value of each ``return`` among ``inside``."""
    return [n.value for n in inside if isinstance(n, ast.Return)]


def _returned_names(method: Method) -> list[str]:
    """Return each bare name ``method`` returns."""
    values = _returned(list(ast.walk(method)))
    return [v.id for v in values if isinstance(v, ast.Name)]


def _values(method: Method) -> list[ast.AST]:
    """Return the reads of the instance of ``method`` that are values."""
    inside = list(ast.walk(method))
    spared = set(map(id, _spared(method, inside)))
    reads = _reads(inside, instance(method))
    return [n for n in reads if id(n) not in spared]


def _reads(inside: list[ast.AST], name: str) -> list[ast.Name]:
    """Return each read of ``name`` among ``inside``."""
    names = [n for n in inside if isinstance(n, ast.Name) and n.id == name]
    return [n for n in names if isinstance(n.ctx, ast.Load)]


def _spared(method: Method, inside: list[ast.AST]) -> list[ast.expr | None]:
    """Return the expressions in which the instance of ``method`` is no value."""
    owners = [n.value for n in inside if isinstance(n, ast.Attribute)]
    made = _returned(inside) if method.name == "__new__" else []
    return [*owners, *arguments(inside, _TYPE_READS), *made]
