"""The names convention explains, so no reader finds them mysterious."""

from __future__ import annotations

import ast

from .astnames import name_of

_WORDS = "e f i j k n x y z t fd id io ok db os re ws"
_SHORT_NAMES = frozenset(_WORDS.split())
"""Conventional short names, matched in any letter case."""
_TYPE_VARIABLES = frozenset({"TypeVar", "ParamSpec", "TypeVarTuple"})


def type_variables(tree: ast.Module) -> frozenset[str]:
    """Return the names ``tree`` binds to a type variable."""
    assigned = (n for n in ast.walk(tree) if isinstance(n, ast.Assign))
    return frozenset(
        target.id
        for node in assigned
        if name_of(node.value) in _TYPE_VARIABLES
        for target in node.targets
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
