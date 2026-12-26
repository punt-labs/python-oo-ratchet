"""What an assignment stores a value in that outlives the statement."""

from __future__ import annotations

import ast

from .annotated_names import annotation_names
from .held_names import held_names

__all__ = ["stored_names"]

_CONTAINERS = (
    ast.Tuple,
    ast.List,
    ast.Set,
    ast.Dict,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
)

type _Assignment = ast.Assign | ast.AnnAssign | ast.AugAssign


def stored_names(
    node: _Assignment, local: frozenset[str], *, in_class: bool
) -> list[ast.expr]:
    """Return the names the assignment ``node`` stores.

    ``in_class`` says it is made in a class body, and ``local`` holds the
    names local to the function it is in. A field takes any value, and so
    does an item of a container that is not local. Such a name given a
    container, or such a container grown with one, holds what is in it. A
    field's annotation names its classes.
    """
    match node:
        case ast.Assign(targets=targets, value=value):
            return _assigned(_flat(targets), value, local, in_class=in_class)
        case ast.AugAssign(target=target, value=grown):
            return _grown(target, grown, local, in_class=in_class)
        case _:
            pass
    stored = _assigned([node.target], node.value, local, in_class=in_class)
    noted = _is_field([node.target], in_class=in_class)
    return stored + (annotation_names(node.annotation) if noted else [])


def _assigned(
    targets: list[ast.expr],
    value: ast.expr | None,
    local: frozenset[str],
    *,
    in_class: bool,
) -> list[ast.expr]:
    """Return what assigning ``value`` to ``targets`` stores."""
    items = (t for t in targets if isinstance(t, ast.Subscript))
    if _is_field(targets, in_class=in_class) or any(_shares(t, local) for t in items):
        return held_names([value])
    kept = isinstance(value, _CONTAINERS) and any(_shares(t, local) for t in targets)
    return held_names([value]) if kept else []


def _grown(
    target: ast.expr, value: ast.expr, local: frozenset[str], *, in_class: bool
) -> list[ast.expr]:
    """Return what ``target += value`` or ``target |= value`` stores."""
    if _is_field([target], in_class=in_class):
        return held_names([value])
    kept = isinstance(value, _CONTAINERS) and _shares(target, local)
    return held_names([value]) if kept else []


def _is_field(targets: list[ast.expr], *, in_class: bool) -> bool:
    """Return whether one of ``targets``, assigned here, is a field."""
    return in_class or any(isinstance(t, ast.Attribute) for t in targets)


def _shares(target: ast.expr, local: frozenset[str]) -> bool:
    """Return whether what ``target`` names is not among the ``local`` names."""
    while isinstance(target, ast.Subscript):
        target = target.value
    return not (isinstance(target, ast.Name) and target.id in local)


def _flat(targets: list[ast.expr]) -> list[ast.expr]:
    """Return ``targets`` with each tuple or list among them taken apart."""
    pending = list(targets)
    found: list[ast.expr] = []
    while pending:
        target = pending.pop()
        if isinstance(target, (ast.Tuple, ast.List)):
            pending.extend(target.elts)
        else:
            found.append(target)
    return found
