"""Which class names a tree uses as a value, and not only to call a function."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING

from .syntax_nodes import functions_in, of_kind, quoted_names

if TYPE_CHECKING:
    from collections.abc import Iterable

    from oo_ratchet.core.domain.modules import Module

__all__ = ["held_as_values"]

_UNBOUND = frozenset({"staticmethod", "classmethod"})
_PLAIN = _UNBOUND | {"property", "override"}
_MARKS = frozenset(
    {"dataclass", "final", "runtime_checkable", "dataclass_transform", "deprecated"}
)


def held_as_values(
    modules: Iterable[Module], calls: frozenset[int] = frozenset()
) -> frozenset[str]:
    """Return the class names ``modules``, the modules of one scan, use as a value.

    Every class is taken to be used as a value unless the tree shows the
    opposite: it mentions the class name outside the class's own body, and
    each such mention is ``Name.method(...)`` where ``method`` is a static or
    class method of the class. Such a class is a set of functions under one
    name. Any other mention can hold the class or an instance of it: the name
    passed, assigned, returned, stored, named in an annotation, used as a
    base class or called, or one of its methods read without being called. A
    name in a string counts when the string reads as an expression: a quoted
    annotation (``codec: "Name"``) or an entry of ``__all__``. A class the
    tree names nowhere outside its own body is used as a value too: nothing
    shows how it is used, and code outside the tree may hold it.

    A class one of whose methods has a decorator other than ``staticmethod``,
    ``classmethod``, ``property`` and ``override`` is used as a value: the
    decorator registers the method with whatever calls it
    (``@app.command()``). So is a class with a decorator of its own other
    than ``dataclass``, ``final``, ``runtime_checkable``,
    ``dataclass_transform`` and ``deprecated``: the decorator is handed the
    class (``@register``). A class imported under another name (``from .a
    import Codec as C``) is used as a value when the tree mentions that other
    name, however it is mentioned. Names are bare, as in the other class
    rules, so a name two classes of the tree share counts as used as a value.

    ``calls`` holds the ``id`` of more mentions to read as calls: the ``Name``
    of each ``Name().method(...)``, for a rule that counts one as no value.
    """
    nodes = [node for module in modules for node in ast.walk(module.tree)]
    classes = of_kind(nodes, ast.ClassDef)
    names = {c.name for c in classes}
    sole = _sole(classes)
    called = _only_called(nodes, sole, calls) & {c.name for c in sole}
    return frozenset(names - called)


def _sole(classes: list[ast.ClassDef]) -> list[ast.ClassDef]:
    """Return those of ``classes`` whose name no other of them has."""
    declared = Counter(c.name for c in classes)
    return [c for c in classes if declared[c.name] == 1]


def _only_called(
    nodes: list[ast.AST], classes: list[ast.ClassDef], built: frozenset[int]
) -> set[str]:
    """Return the names of those of ``classes`` that ``nodes`` only call.

    The class is named outside its own body, each time as the owner of a call
    of its own static or class method or as a mention in ``built``, and no
    decorator registers a method of it.
    """
    own = set(map(id, _own(classes)))
    spot = [n for n in nodes if id(n) in built]
    found = [*_called(nodes, classes), *spot]
    calls = [n for n in found if id(n) not in own]
    quiet = own.union(map(id, calls))
    held = _mentioned(nodes, quiet) | _quoted(nodes, classes) | _registered(classes)
    return set(map(_name, calls)) - held - _aliased(nodes)


def _mentioned(nodes: list[ast.AST], quiet: set[int]) -> set[str]:
    """Return each name ``nodes`` mention, but for the mentions in ``quiet``."""
    return {_name(n) for n in nodes if id(n) not in quiet}


def _aliased(nodes: list[ast.AST]) -> set[str]:
    """Return each name imported under another name that ``nodes`` then mention."""
    renamed = _renamed(nodes)
    return {renamed[n.id] for n in of_kind(nodes, ast.Name) if n.id in renamed}


def _renamed(nodes: list[ast.AST]) -> dict[str, str]:
    """Return the imported name behind each ``from ... import name as other``."""
    imports = of_kind(nodes, ast.ImportFrom)
    return {a.asname: a.name for node in imports for a in node.names if a.asname}


def _quoted(nodes: list[ast.AST], classes: list[ast.ClassDef]) -> set[str]:
    """Return each name a string among ``nodes`` mentions when read as an expression.

    A string in the body of one of ``classes`` does not mention that class.
    """
    strings = [(id(n), n.value) for n in of_kind(nodes, ast.Constant)]
    texts = [(at, text) for at, text in strings if isinstance(text, str)]
    inside = {id(n): c.name for c in classes for n in ast.walk(c)}
    found = {(_name(q), at) for at, text in texts for q in quoted_names(text)}
    return {name for name, at in found if inside.get(at) != name}


def _registered(classes: list[ast.ClassDef]) -> set[str]:
    """Return the names of those of ``classes`` a decorator registers.

    The decorator is on one of its methods, or on the class itself.
    """
    return {c.name for c in classes if _registers(c) or _taken(c)}


def _taken(node: ast.ClassDef) -> bool:
    """Return whether a decorator of the class ``node`` is handed the class.

    Every decorator is, but for those that only mark the class (``_MARKS``).
    """
    plain = (d.func if isinstance(d, ast.Call) else d for d in node.decorator_list)
    return bool(set(map(_name, plain)) - _MARKS)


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
