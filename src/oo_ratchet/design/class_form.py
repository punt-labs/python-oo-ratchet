"""What a class reads like once its own data is left out."""

from __future__ import annotations

import ast
from collections.abc import Mapping
from hashlib import sha256
from typing import cast

__all__ = ["Form", "class_form"]

_EMPTY_BUILDERS = (["return super().__new__(cls)"], ["return object.__new__(cls)"])

type Form = str
"""A digest: two forms are equal when what they were read from reads alike."""


def class_form(node: ast.ClassDef) -> Form:
    """Return the form of the bases, decorators and body of ``node``.

    Its name, its constants and the collections that hold only data are
    blanked. ``__slots__`` and a ``__new__`` that only builds the object are
    left out: they do nothing a class without them does not do.
    """
    body = [s for s in node.body if not (_is_slots(s) or _is_empty_builder(s))]
    parts = (node.bases, node.keywords, node.type_params, node.decorator_list, body)
    local = _local_names(node)
    forms = _forms(node, node.name, local)
    return _digest(*(_value_form(part, node.name, forms) for part in parts))


def _is_slots(stmt: ast.stmt) -> bool:
    return isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "__slots__"


def _is_empty_builder(stmt: ast.stmt) -> bool:
    """Return whether ``stmt`` is a ``__new__`` that only builds the object."""
    if not isinstance(stmt, ast.FunctionDef) or stmt.name != "__new__":
        return False
    return [ast.unparse(s) for s in _without_text(stmt.body)] in _EMPTY_BUILDERS


def _without_text(nodes: list[ast.stmt]) -> list[ast.stmt]:
    """Return ``nodes`` without docstrings and other bare constants."""
    return [n for n in nodes if not _is_text(n)]


def _is_text(node: object) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)


def _local_names(node: ast.ClassDef) -> frozenset[str]:
    """Return the parameters and variables of the methods of ``node``."""
    every = list(ast.walk(node))
    params = {part.arg for part in every if isinstance(part, ast.arg)}
    names = [part for part in every if isinstance(part, ast.Name)]
    return frozenset(params | {n.id for n in names if isinstance(n.ctx, ast.Store)})


def _digest(*parts: str) -> Form:
    return sha256(repr(parts).encode()).hexdigest()


def _forms(root: ast.AST, own: str, local: frozenset[str]) -> dict[int, Form]:
    """Return the form of every node of ``root``, keyed by its ``id``.

    ``own`` is the name of the class, and ``local`` holds the names its methods
    bind. No recursion: a tree may be deeper than calls can nest.
    """
    forms: dict[int, Form] = {}
    running: set[int] = set()  # the nodes that call a function, or hold one
    # ``ast.walk`` gives parents before children.
    for node in reversed(list(ast.walk(root))):
        entries = ast.iter_child_nodes(node)
        calls = [forms[id(e)] for e in entries if id(e) in running]
        if calls or _runs(node):
            running.add(id(node))
        forms[id(node)] = _node_form(node, own, local, forms, calls)
    return forms


def _node_form(
    node: ast.AST,
    own: str,
    local: frozenset[str],
    forms: Mapping[int, Form],
    calls: list[Form],
) -> Form:
    """Return what one node reads like, its children already in ``forms``.

    ``calls`` holds the forms of the children that call a function, or hold one.
    """
    if isinstance(node, ast.Constant):
        return _digest("data")
    if _is_table(node, local):
        # Only the entries that call a function count, each once. Every other
        # entry is data, ``Spec("leaf", LeafCodec)`` too. So tables of
        # ``re.compile(...)`` read the same whatever their patterns and their
        # length, unless their flags differ.
        return _digest("data", *sorted(set(calls)))
    fields = (_value_form(v, own, forms) for _, v in ast.iter_fields(node))
    return _digest(type(node).__name__, *fields)


def _value_form(value: object, own: str, forms: Mapping[int, Form]) -> Form:
    """Return the form of ``value``, a field of a node or a part of the class."""
    if isinstance(value, ast.AST):
        return forms[id(value)]
    if not isinstance(value, list):
        return _digest("own") if value == own else _digest("leaf", str(value))
    parts = _without_text(cast("list[ast.stmt]", value))
    return _digest("list", *(_value_form(part, own, forms) for part in parts))


def _is_table(node: ast.AST, local: frozenset[str]) -> bool:
    """Return whether ``node`` is a collection that reads no name in ``local``.

    A collection that reads ``self`` or a variable is code.
    """
    if not isinstance(node, (ast.Tuple, ast.List, ast.Set, ast.Dict)):
        return False
    return not any(isinstance(n, ast.Name) and n.id in local for n in ast.walk(node))


def _runs(node: ast.AST) -> bool:
    """Return whether ``node`` calls what is written as a function, not a class.

    ``build()`` and ``os.getcwd()`` are; ``Spec()``, ``codecs.Leaf()`` and
    ``Tree.spec()`` are a class or come from one. ``Spec().up()`` is a method.
    """
    if not isinstance(node, ast.Call):
        return False
    called = node.func
    names = [called.attr] if isinstance(called, ast.Attribute) else []
    while isinstance(called, ast.Attribute):
        called = called.value
    names += [called.id] if isinstance(called, ast.Name) else []
    return bool(names) and all(name.lstrip("_")[:1].islower() for name in names)
