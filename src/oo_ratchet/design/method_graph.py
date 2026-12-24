"""LCOM4 components of instance methods, excluding initialization hooks."""

from __future__ import annotations

import ast
from itertools import combinations

from oo_ratchet.core.domain.astnames import (
    Method,
    is_property,
    is_setter,
    is_static_or_class,
)
from oo_ratchet.core.domain.declaration import Declaration
from oo_ratchet.core.domain.function_shape import FunctionShape

type _Footprint = tuple[str, set[str], set[str]]


def method_components(owner: Declaration) -> int:
    """Join methods through shared self fields or direct calls to each other.

    Count the method connectivity of the class declaration ``owner``. Return
    one for classes below three methods or with nothing to connect.
    """
    methods = _methods(owner)
    if len(methods) < 3:
        return 1
    names = {n.name for n in _members(owner)}
    prints = [_footprint(m, names) for m in methods]
    return _count(prints) if _has_edges(prints) else 1


def _has_edges(prints: list[_Footprint]) -> bool:
    """Return False when no method touches a field or calls a sibling."""
    return any(fields or calls for _, fields, calls in prints)


def _methods(owner: Declaration) -> list[Declaration]:
    return [
        Declaration(owner.module, n, f"{owner.symbol}.{n.name}", "method")
        for n in _members(owner)
        if n.name not in {"__init__", "__new__", "__post_init__"}
        and not is_static_or_class(n)
    ]


def _members(owner: Declaration) -> list[Method]:
    node = owner.node
    if not isinstance(node, ast.ClassDef):
        return []
    return [
        n
        for n in node.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not _is_accessor(n)
    ]


def _is_accessor(node: Method) -> bool:
    return is_property(node) or is_setter(node)


def _footprint(owner: Declaration, methods: set[str]) -> _Footprint:
    nodes = FunctionShape(owner).nodes()
    called = _called(nodes, methods)
    fields = {n.attr for n in _attributes(nodes) if n not in called}
    return (owner.node.name, fields, {n.attr for n in called})


def _called(nodes: list[ast.AST], methods: set[str]) -> set[ast.Attribute]:
    targets = {n.func for n in nodes if isinstance(n, ast.Call)}
    return {n for n in _attributes(nodes) if n in targets and n.attr in methods}


def _attributes(nodes: list[ast.AST]) -> set[ast.Attribute]:
    return {
        n
        for n in nodes
        if isinstance(n, ast.Attribute)
        and isinstance(n.value, ast.Name)
        and n.value.id == "self"
    }


def _count(footprints: list[_Footprint]) -> int:
    parents = list(range(len(footprints)))
    for i, j in combinations(range(len(footprints)), 2):
        if _connected(footprints[i], footprints[j]):
            parents[_root(parents, j)] = _root(parents, i)
    return len({_root(parents, i) for i in range(len(parents))})


def _connected(left: _Footprint, right: _Footprint) -> bool:
    return bool(left[1] & right[1]) or left[0] in right[2] or right[0] in left[2]


def _root(parents: list[int], index: int) -> int:
    while parents[index] != index:
        index = parents[index]
    return index
