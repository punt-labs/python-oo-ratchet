"""Syntactic binding counts, independent of ordering or control flow."""

from __future__ import annotations

import ast
from collections import Counter

from .declaration import Declaration
from .function_shape import FunctionShape
from .scopes import bound_names, scope_children


def receiver_binding_counts(owner: Declaration) -> Counter[str]:
    """Count the local bindings and declarations of the function ``owner`` declares.

    Parameters, writes, captures, declarations and deletions count alike,
    without entering nested bodies.
    """
    writes = Counter(a.arg for a in FunctionShape(owner).parameters())
    for node in _nodes(owner):
        writes.update(bound_names(node))
    return writes


def _nodes(owner: Declaration) -> list[ast.AST]:
    pending: list[ast.AST] = list(reversed(owner.node.body))
    out: list[ast.AST] = []
    while pending:
        node = pending.pop()
        out.append(node)
        pending.extend(reversed(scope_children(node)))
    return out
