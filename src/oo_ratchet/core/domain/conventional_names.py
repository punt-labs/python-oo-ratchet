"""The names convention explains, so no reader finds them mysterious."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from .astnames import name_of

_WORDS = "e f i j k n x y z t fd id io ok db os re ws"
_SHORT_NAMES = frozenset(_WORDS.split())
"""Conventional short names, matched in any letter case."""
_TYPE_VARIABLES = frozenset({"TypeVar", "ParamSpec", "TypeVarTuple"})


def type_variables(tree: ast.Module) -> frozenset[str]:
    """Return the names ``tree`` binds to a type variable."""
    return frozenset(
        target.id
        for value, targets in _assignments(tree)
        if name_of(value) in _TYPE_VARIABLES
        for target in targets
        if isinstance(target, ast.Name)
    )


def is_conventional(name: str, types: frozenset[str], *, local: bool) -> bool:
    """Return whether convention excuses ``name`` for being short.

    ``types`` are the module's type variables. ``local`` says ``name`` is a
    function's parameter or local, where a leading underscore means unused.
    """
    if local and name.startswith("_"):
        return True
    return name in types or name.lstrip("_").lower() in _SHORT_NAMES


def _assignments(tree: ast.Module) -> Iterator[tuple[ast.expr, list[ast.expr]]]:
    """Yield each value ``tree`` assigns and its targets, annotated or not."""
    for node in ast.walk(tree):
        match node:
            case ast.Assign(value=value, targets=targets):
                yield value, targets
            case ast.AnnAssign(value=ast.expr() as value, target=target):
                yield value, [target]
            case _:
                pass
