"""The names a value hands on."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["held_names"]


def held_names(values: Iterable[ast.expr | None]) -> list[ast.expr]:
    """Return the names ``values`` hand on: each itself, or the class it builds.

    Containers, comprehensions, conditionals, ``or`` and ``:=`` are looked
    through. A string is a string here, not a quoted name.
    """
    pending = list(values)
    found: list[ast.expr] = []
    while pending:
        value = pending.pop()
        if isinstance(value, (ast.Name, ast.Attribute)):
            found.append(value)
        elif isinstance(value, ast.Call):
            found.append(value.func)
        else:
            pending.extend(_parts(value))
    return found


def _parts(value: ast.expr | None) -> list[ast.expr]:
    """Return the values inside ``value`` that it hands on with itself."""
    match value:
        case ast.Tuple(elts=parts) | ast.List(elts=parts) | ast.Set(elts=parts):
            return parts
        case ast.Dict(keys=keys, values=values):
            return [*filter(None, keys), *values]
        case ast.IfExp(body=body, orelse=orelse):
            return [body, orelse]
        case ast.BoolOp(values=values):
            return values
        case ast.Starred(value=inner) | ast.NamedExpr(value=inner):
            return [inner]
        case _:
            pass
    return _produced(value)


def _produced(value: ast.expr | None) -> list[ast.expr]:
    """Return what each item of the comprehension ``value`` is made of."""
    if isinstance(value, ast.DictComp):
        return [value.key, value.value]
    made = (ast.ListComp, ast.SetComp, ast.GeneratorExp)
    return [value.elt] if isinstance(value, made) else []
