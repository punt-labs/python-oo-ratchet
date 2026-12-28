"""The short names a reader knows by convention, so no one finds them mysterious."""

from __future__ import annotations

import ast

from .astnames import name_of

_WORDS = "e f i j k n x y z t fd id io ok db os re ws"
CONVENTIONAL = frozenset(_WORDS.split())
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
