"""What a class reads like once its own data is left out."""

from __future__ import annotations

import ast
from typing import cast

__all__ = ["Form", "class_form"]

_EMPTY_BUILDERS = (["return super().__new__(cls)"], ["return object.__new__(cls)"])

type Form = str | tuple[Form, ...]


def class_form(node: ast.ClassDef) -> Form:
    """Return the bases, decorators and body of ``node`` as nested tuples.

    Its name, constants and literal collections are blanked. ``__slots__`` and
    a ``__new__`` that only builds the object are left out: they do nothing a
    class without them does not do.
    """
    body = [s for s in node.body if not (_is_slots(s) or _is_empty_builder(s))]
    parts = (node.bases, node.decorator_list, body)
    return tuple(_form(part, node.name) for part in parts)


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


def _form(value: object, own: str) -> Form:
    """Return the form of ``value``, a part of the syntax tree of class ``own``."""
    if isinstance(value, list):
        return tuple(
            _form(v, own) for v in _without_text(cast("list[ast.stmt]", value))
        )
    if isinstance(value, ast.AST):
        return _node_form(value, own)
    return "<own>" if value == own else str(value)


def _node_form(node: ast.AST, own: str) -> Form:
    if _is_data(node):
        return "<data>"
    fields = (_form(v, own) for _, v in ast.iter_fields(node))
    return (type(node).__name__, *fields)


def _is_data(node: ast.AST) -> bool:
    """Return whether ``node`` is a constant or a literal collection."""
    if isinstance(node, (ast.Tuple, ast.List)):
        return isinstance(node.ctx, ast.Load)
    return isinstance(node, (ast.Constant, ast.Dict, ast.Set))
