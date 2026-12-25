"""Which class names a tree uses as a value, and not only to call a function."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING

from .syntax_nodes import functions_in, of_kind

if TYPE_CHECKING:
    from collections.abc import Iterable

    from oo_ratchet.core.domain.modules import Module

__all__ = ["held_as_values"]

_UNBOUND = frozenset({"staticmethod", "classmethod"})
_PLAIN = _UNBOUND | {"property", "override"}


def held_as_values(modules: Iterable[Module]) -> frozenset[str]:
    """Return the class names ``modules``, the modules of one scan, use as a value.

    A class is used as a value when something can hold it or an instance of
    it: its name is passed, assigned, returned, stored, named in an
    annotation, used as a base class or called, or one of its methods is
    read without being called. Two mentions hold nothing: the name inside the
    class's own body, and ``Name.method(...)`` where ``method`` is a static
    or class method of the class. A class with those mentions alone, or with
    none, is a set of functions under one name.

    A class one of whose methods has a decorator other than ``staticmethod``,
    ``classmethod``, ``property`` and ``override`` is used as a value too:
    the decorator registers the method with whatever calls it
    (``@app.command()``). Names are bare, as in the other class rules, so a
    name two classes of the tree share counts as used as a value.
    """
    nodes = [node for module in modules for node in ast.walk(module.tree)]
    classes = of_kind(nodes, ast.ClassDef)
    sole = _sole(classes)
    names = {c.name for c in classes}
    shared = names - {c.name for c in sole}
    return frozenset(shared | names & (_mentioned(nodes, sole) | _registered(sole)))


def _sole(classes: list[ast.ClassDef]) -> list[ast.ClassDef]:
    """Return those of ``classes`` whose name no other of them has."""
    declared = Counter(c.name for c in classes)
    return [c for c in classes if declared[c.name] == 1]


def _mentioned(nodes: list[ast.AST], classes: list[ast.ClassDef]) -> set[str]:
    """Return each name ``nodes`` mention in a way that can hold what it names.

    A mention of one of ``classes`` in its own body, or as the owner of a
    call of its own static or class method, is left out.
    """
    quiet = {id(n) for n in (*_own(classes), *_called(nodes, classes))}
    return {_name(n) for n in nodes if id(n) not in quiet}


def _registered(classes: list[ast.ClassDef]) -> set[str]:
    """Return the names of those of ``classes`` with a method a decorator registers."""
    return {c.name for c in classes if _registers(c)}


def _own(classes: list[ast.ClassDef]) -> list[ast.AST]:
    """Return each mention of the name of one of ``classes`` in its own body."""
    return [n for c in classes for n in ast.walk(c) if _name(n) == c.name]


def _called(nodes: list[ast.AST], classes: list[ast.ClassDef]) -> list[ast.expr]:
    """Return the ``Name`` of each ``Name.method(...)`` among ``nodes``.

    ``Name`` is one of ``classes`` and ``method`` a static or class method of it.
    """
    unbound = {c.name: _decorated(c, _UNBOUND) for c in classes}
    callees = of_kind([n.func for n in of_kind(nodes, ast.Call)], ast.Attribute)
    return [f.value for f in callees if f.attr in unbound.get(_name(f.value), ())]


def _decorated(node: ast.ClassDef, wanted: frozenset[str]) -> set[str]:
    """Return the methods of ``node`` with a decorator among ``wanted``."""
    methods = functions_in(node.body)
    return {m.name for m in methods if wanted.intersection(_decorators(m))}


def _registers(node: ast.ClassDef) -> bool:
    """Return whether a method of ``node`` has a decorator that registers it."""
    return any(_decorators(m) - _PLAIN for m in functions_in(node.body))


def _decorators(method: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Return the decorators of ``method``, each without the module it is read from.

    ``typing.override`` gives ``override``; ``app.command()`` gives ``command()``.
    """
    return {ast.unparse(d).rpartition(".")[2] for d in method.decorator_list}


def _name(node: ast.AST) -> str:
    """Return the name ``node`` mentions: ``Name``, or the ``Name`` of ``x.Name``."""
    if isinstance(node, ast.Name):
        return node.id
    return node.attr if isinstance(node, ast.Attribute) else ""
