"""What the local names of one method stand for."""

from __future__ import annotations

import ast
from collections import Counter

from oo_ratchet.core.domain.astnames import Method

from .receivers import self_field


def bindings(method: Method) -> Counter[str]:
    """Return how often each name is bound anywhere in ``method``.

    A parameter, an assignment or ``del``, a ``def``, ``class``, import,
    ``except``, ``match`` capture, ``global`` or ``nonlocal`` binds a name, in
    nested scopes too; the method's own name is no local of it. A name counted
    once holds what that one binding gave it.
    """
    inside = (n for child in ast.iter_child_nodes(method) for n in ast.walk(child))
    return Counter(name for node in inside for name in _bound(node))


def aliases(method: Method) -> dict[int, list[ast.Name]]:
    """Return, by the id of each ``self.F`` copied to a local, the local's reads.

    The local is bound once in the method, by ``b = self.F`` alone, and read
    at least once: every read of it is then a read of the field.
    """
    bound = bindings(method)
    copies = {
        name: id(value)
        for name, value in map(_copy, ast.walk(method))
        if value is not None and bound[name] == 1
    }
    reads: dict[int, list[ast.Name]] = {}
    names = (node for node in ast.walk(method) if isinstance(node, ast.Name))
    for node in names:
        if node.id in copies and isinstance(node.ctx, ast.Load):
            reads.setdefault(copies[node.id], []).append(node)
    return reads


def _copy(node: ast.AST) -> tuple[str, ast.Attribute | None]:
    """Return the local and the ``self.F`` of a ``b = self.F`` statement."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target: ast.expr = node.targets[0]
    elif isinstance(node, ast.AnnAssign):
        target = node.target
    else:
        return "", None
    value = node.value
    if isinstance(target, ast.Name) and isinstance(value, ast.Attribute):
        return target.id, value if self_field(value) else None
    return "", None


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
