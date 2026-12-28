"""The names the annotations of a definition or a field mention."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.quoted import expression_in

from .held_names import held_names
from .syntax_nodes import bare_name, of_kind

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["annotation_names", "declared_names"]


def annotation_names(annotation: ast.expr | None) -> list[ast.expr]:
    """Return every name ``annotation`` annotates with, quoted parts included.

    A dotted name is one name: ``Name.Inner`` does not mention ``Name``. A
    string of ``Literal``, the metadata of ``Annotated`` and a call mention
    nothing.
    """
    pending = [annotation]
    found: list[ast.expr] = []
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.Name, ast.Attribute)):
            found.append(node)
        elif isinstance(node, ast.Constant):
            pending.append(_quoted(node.value))
        else:
            pending.extend(_annotating(node))
    return found


def declared_names(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
) -> list[ast.expr]:
    """Return what the signature and type parameter bounds of ``node`` name.

    The defaults of a function are values it is given, so they count too.
    """
    bounds = [p.bound for p in node.type_params if isinstance(p, ast.TypeVar)]
    if isinstance(node, ast.ClassDef):
        return _each_named(bounds)
    args = node.args
    notes = [a.annotation for a in of_kind(ast.walk(args), ast.arg)]
    named = _each_named([*bounds, *notes, node.returns])
    return named + held_names([*args.defaults, *args.kw_defaults])


def _each_named(annotations: Iterable[ast.expr | None]) -> list[ast.expr]:
    return [name for note in annotations for name in annotation_names(note)]


def _quoted(value: object) -> ast.expr | None:
    return expression_in(value) if isinstance(value, str) else None


def _annotating(node: ast.expr | None) -> list[ast.expr]:
    """Return the parts of the annotation ``node`` that annotate."""
    match node:
        case None | ast.Call():
            return []
        case ast.Subscript(value=form, slice=inner):
            return [form, *_arguments(bare_name(form), inner)]
        case _:
            pass
    return [c for c in ast.iter_child_nodes(node) if isinstance(c, ast.expr)]


def _arguments(form: str, inner: ast.expr) -> list[ast.expr]:
    """Return the arguments of the subscripted ``form`` that are annotations."""
    if form == "Literal":
        return []
    if form == "Annotated" and isinstance(inner, ast.Tuple):
        return inner.elts[:1]
    return [inner]
