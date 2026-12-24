"""Bare open calls are builtin candidates only without any module-wide binding."""

from __future__ import annotations

import ast


def builtin_open_calls(tree: ast.Module) -> list[ast.Call]:
    """Return bare open calls unless that name is bound anywhere in the tree.

    Use whole-module syntax rather than approximate Python's lexical scopes.
    """
    if any(_binds_open(node) for node in ast.walk(tree)):
        return []
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and _is_bare_open(node)
    ]


def _is_bare_open(node: ast.Call) -> bool:
    return isinstance(node.func, ast.Name) and node.func.id == "open"


def _binds_open(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id == "open" and isinstance(node.ctx, ast.Store)
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return any(
            (alias.asname or alias.name.split(".")[0]) == "open" for alias in node.names
        )
    return _named_binding(node) == "open"


def _named_binding(node: ast.AST) -> str | None:
    if isinstance(node, ast.arg):
        return node.arg
    if isinstance(node, ast.MatchMapping):
        return node.rest
    if isinstance(
        node,
        (
            ast.FunctionDef,
            ast.AsyncFunctionDef,
            ast.ClassDef,
            ast.ExceptHandler,
            ast.MatchAs,
            ast.MatchStar,
        ),
    ):
        return node.name
    return None
