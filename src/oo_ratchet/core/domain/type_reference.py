"""Direct names in annotations, with quoted spellings parsed as syntax."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from .quoted import expressions_in


def type_name(node: ast.expr | None) -> str:
    """Return a dotted name, or "" for anything that is not a direct reference.

    Calls, containers and arbitrary expressions are never turned into class
    types; a quoted spelling is parsed as an expression and read the same way.
    """
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{type_name(node.value)}.{node.attr}"
    if isinstance(node, ast.Constant):
        return next(map(type_name, expressions_in(node.value)), "")
    return ""


def unions(annotation: ast.expr) -> Iterator[list[ast.expr]]:
    """Yield the members of each union written anywhere in ``annotation``."""
    pending = [annotation]
    for node in pending:
        if members := _members(node):
            yield members
        pending += members or _within(node)


def _members(node: ast.expr) -> list[ast.expr]:
    """Return the members of ``A | B`` or ``Union[A, B]``, else nothing."""
    match node:
        case ast.BinOp(op=ast.BitOr()):
            return [*_side(node.left), *_side(node.right)]
        case ast.Subscript(slice=ast.Tuple(elts=held)) if _is_form(node, "Union"):
            return held
        case _:
            return []


def _side(node: ast.expr) -> list[ast.expr]:
    """Return what one side of a ``|`` adds to its union."""
    return _members(node) or [node]


def _within(node: ast.expr) -> list[ast.expr]:
    """Return the annotations to look for a union in, one level down.

    The text of a ``Literal`` is a value, not an annotation.
    """
    if isinstance(node, ast.Constant):
        return expressions_in(node.value)
    if _is_form(node, "Literal"):
        return []
    return [c for c in ast.iter_child_nodes(node) if isinstance(c, ast.expr)]


def _is_form(node: ast.expr, form: str) -> bool:
    """Return whether ``node`` subscripts the typing form ``form``."""
    if not isinstance(node, ast.Subscript):
        return False
    return type_name(node.value).rsplit(".", 1)[-1] == form
