"""What a class reads like once its own data is left out."""

from __future__ import annotations

import ast
from typing import cast

__all__ = ["Form", "class_form"]

_EMPTY_BUILDERS = (["return super().__new__(cls)"], ["return object.__new__(cls)"])

type Form = str | tuple[Form, ...]


def class_form(node: ast.ClassDef) -> Form:
    """Return the bases, decorators and body of ``node`` as nested tuples.

    Its name, its constants and the collections that hold only data are
    blanked. ``__slots__`` and a ``__new__`` that only builds the object are
    left out: they do nothing a class without them does not do.
    """
    body = [s for s in node.body if not (_is_slots(s) or _is_empty_builder(s))]
    parts = (node.bases, node.keywords, node.type_params, node.decorator_list, body)
    local = _local_names(node)
    return tuple(_form(part, node.name, local) for part in parts)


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


def _form(value: object, own: str, local: frozenset[str]) -> Form:
    """Return the form of ``value``, a part of the syntax tree of class ``own``.

    ``local`` holds the names the methods of the class bind.
    """
    if isinstance(value, list):
        parts = _without_text(cast("list[ast.stmt]", value))
        return tuple(_form(part, own, local) for part in parts)
    if isinstance(value, ast.AST):
        return _node_form(value, own, local)
    return "<own>" if value == own else str(value)


def _node_form(node: ast.AST, own: str, local: frozenset[str]) -> Form:
    if _is_data(node, local):
        return "<data>"
    fields = (_form(v, own, local) for _, v in ast.iter_fields(node))
    return (type(node).__name__, *fields)


def _is_data(node: ast.AST, local: frozenset[str]) -> bool:
    """Return whether ``node`` is a constant or a literal collection of data.

    A collection is data when it reads no name in ``local`` and calls nothing
    but what a class gives: ``[Spec("leaf", LeafCodec, make=build_leaf)]`` is a
    table. One that reads ``self`` or a variable, or calls a function, is code.
    """
    if not isinstance(node, (ast.Tuple, ast.List, ast.Set, ast.Dict)):
        return isinstance(node, ast.Constant)
    parts = list(ast.walk(node))
    return not (any(_reads(p, local) for p in parts) or any(map(_runs, parts)))


def _reads(node: ast.AST, local: frozenset[str]) -> bool:
    return isinstance(node, ast.Name) and node.id in local


def _runs(node: ast.AST) -> bool:
    """Return whether ``node`` calls what is written as a function, not a class.

    ``build()`` and ``os.getcwd()`` are; ``Spec()``, ``codecs.Leaf()`` and
    ``Tree.spec()`` are a class or come from one.
    """
    if not isinstance(node, ast.Call):
        return False
    called = node.func
    names = [called.attr] if isinstance(called, ast.Attribute) else []
    while isinstance(called, ast.Attribute):
        called = called.value
    names += [called.id] if isinstance(called, ast.Name) else ["Made"]
    return all(name.lstrip("_")[:1].islower() for name in names)
