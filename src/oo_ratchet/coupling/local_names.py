"""What the local names of one method stand for."""

from __future__ import annotations

import ast
from collections import Counter

from oo_ratchet.core.domain.astnames import Method


def bindings(method: Method) -> Counter[str]:
    """Return how often each name is bound anywhere in ``method``.

    A parameter, an assignment or ``del``, a ``def``, ``class``, import,
    ``except``, ``match`` capture, ``global`` or ``nonlocal`` binds a name, in
    nested scopes too. A name counted once holds what that one binding gave it.
    """
    return Counter(name for node in ast.walk(method) for name in _bound(node))


def _bound(node: ast.AST) -> list[str]:
    """Return the names ``node`` itself binds."""
    if isinstance(node, ast.Name):
        return [] if isinstance(node.ctx, ast.Load) else [node.id]
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, ast.alias):
        return [(node.asname or node.name).partition(".")[0]]
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return node.names
    name = getattr(node, "rest", None) or getattr(node, "name", None)
    return [name] if isinstance(name, str) else []
