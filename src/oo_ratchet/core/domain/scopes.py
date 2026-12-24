"""Walk the nodes that share one scope, without entering nested bodies."""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterable

from .parsed import is_list


def scope_children(node: ast.AST) -> list[ast.AST]:
    """Return the child nodes of ``node`` that share its scope."""
    if isinstance(
        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
    ):
        return [
            child
            for field, value in ast.iter_fields(node)
            if field != "body"
            for child in _values(value)
        ]
    return list(ast.iter_child_nodes(node))


def bound_names(node: ast.AST) -> list[str]:
    """Return the names ``node`` binds, stores or deletes."""
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return node.names
    single = _single(node)
    return [single] if single else _imports(node)


def binding_counts(nodes: Iterable[ast.AST]) -> Counter[str]:
    """Return how many times ``nodes`` bind each name; above 1 is ambiguous."""
    return Counter(name for node in nodes for name in bound_names(node))


def module_nodes(tree: ast.Module) -> list[ast.AST]:
    """Return every node of ``tree`` that shares a scope with the module."""
    pending: list[ast.AST] = list(reversed(tree.body))
    out: list[ast.AST] = []
    while pending:
        node = pending.pop()
        out.append(node)
        pending.extend(reversed(scope_children(node)))
    return out


def _single(node: ast.AST) -> str | None:
    """Return the one name ``node`` binds, or ``None`` when it binds none or many."""
    if isinstance(node, ast.Name):
        return node.id if isinstance(node.ctx, (ast.Store, ast.Del)) else None
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return node.name
    if isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        return node.name
    if isinstance(node, ast.MatchMapping):
        return node.rest
    return None


def _values(value: object) -> list[ast.AST]:
    if isinstance(value, ast.AST):
        return [value]
    if is_list(value):
        return [node for node in value if isinstance(node, ast.AST)]
    return []


def _imports(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [a.asname or a.name.split(".")[0] for a in node.names]
    if isinstance(node, ast.ImportFrom):
        return [a.asname or a.name for a in node.names]
    return []
