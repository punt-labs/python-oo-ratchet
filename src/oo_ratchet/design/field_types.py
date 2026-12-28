"""The type a class declares for one of its instance fields."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.quoted import expression_in
from oo_ratchet.core.domain.type_reference import type_name

from .syntax_nodes import of_kind

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["declared_type", "direct_types"]

_CONSTRUCTORS = frozenset({"__new__", "__init__"})
_OPTIONAL = frozenset({"Optional", "Union", "type", "Type"})
"""The subscripted names whose arguments say what the value is."""


def declared_type(node: ast.AST, field: str) -> ast.expr | None:
    """Return the type the class ``node`` declares for ``self.<field>``, or None.

    It is the annotation of the field in the class body, else the one where a
    constructor assigns it, else that of the constructor parameter assigned
    to it. None also when ``node`` is no class.
    """
    body = node.body if isinstance(node, ast.ClassDef) else []
    annotated = of_kind(body, ast.AnnAssign)
    in_body = [n.annotation for n in annotated if _is_name(n.target, field)]
    built = [_assigned_type(m, field) for m in _constructors(body)]
    return _first([*in_body, *built])


def _constructors(body: list[ast.stmt]) -> list[ast.FunctionDef]:
    return [m for m in of_kind(body, ast.FunctionDef) if m.name in _CONSTRUCTORS]


def direct_types(
    annotation: ast.expr, through: frozenset[str] = _OPTIONAL
) -> list[ast.expr]:
    """Return the class references ``annotation`` says the value itself may be.

    ``X | None`` and ``Optional[X]`` give ``X``, and so does ``type[X]``, the
    class ``X`` itself; ``Box[int]`` gives ``Box``; a quoted annotation is read
    as written. ``list[X]`` gives ``list``, never ``X``: the value is the list.
    ``through`` names the subscripted names whose arguments are read.
    """
    if isinstance(annotation, ast.Constant):
        return _quoted(annotation.value, through)
    if isinstance(annotation, ast.BinOp):
        left = direct_types(annotation.left, through)
        return left + direct_types(annotation.right, through)
    if isinstance(annotation, ast.Subscript):
        return _subscripted(annotation, through)
    return [annotation] if isinstance(annotation, (ast.Name, ast.Attribute)) else []


def _quoted(value: object, through: frozenset[str]) -> list[ast.expr]:
    """Return the direct types of an annotation written as the string ``value``."""
    if not isinstance(value, str):
        return []
    body = expression_in(value)
    return [] if body is None else direct_types(body, through)


def _subscripted(node: ast.Subscript, through: frozenset[str]) -> list[ast.expr]:
    """Return the direct types of ``X[...]``: its alternatives, or ``X``."""
    if type_name(node.value).rpartition(".")[2] not in through:
        return direct_types(node.value, through)
    inner = node.slice
    parts = inner.elts if isinstance(inner, ast.Tuple) else [inner]
    return [t for part in parts for t in direct_types(part, through)]


def _assigned_type(method: ast.FunctionDef, field: str) -> ast.expr | None:
    """Return the type ``method`` gives ``self.<field>`` where it assigns it.

    An annotated assignment says it; a plain one takes the annotation of the
    parameter it assigns.
    """
    nodes = list(ast.walk(method))
    return _first([*_said(nodes, field), *_passed(method, nodes, field)])


def _said(nodes: list[ast.AST], field: str) -> list[ast.expr]:
    """Return the annotation of each annotated assignment to ``self.<field>``."""
    assigned = of_kind(nodes, ast.AnnAssign)
    return [n.annotation for n in assigned if _is_self_field(n.target, field)]


def _passed(
    method: ast.FunctionDef, nodes: list[ast.AST], field: str
) -> list[ast.expr | None]:
    """Return the annotation of each parameter assigned to ``self.<field>``."""
    args = method.args
    every = (*args.posonlyargs, *args.args, *args.kwonlyargs)
    params = {a.arg: a.annotation for a in every}
    assigned = [n for n in of_kind(nodes, ast.Assign) if _sets(n, field)]
    return [params.get(type_name(n.value)) for n in assigned]


def _sets(stmt: ast.Assign, field: str) -> bool:
    return any(_is_self_field(t, field) for t in stmt.targets)


def _first(found: Iterable[ast.expr | None]) -> ast.expr | None:
    """Return the first of ``found`` that is a type, or None."""
    return next((t for t in found if t is not None), None)


def _is_name(node: ast.expr, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _is_self_field(node: ast.expr, field: str) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == field
        and _is_name(node.value, "self")
    )
