"""Which nodes of a method run on the method's own ``self``."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from oo_ratchet.core.domain.astnames import Method

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def self_field(node: ast.AST) -> str:
    """Return X when ``node`` is ``self.X``, else ""."""
    if not isinstance(node, ast.Attribute):
        return ""
    owner = node.value
    return node.attr if isinstance(owner, ast.Name) and owner.id == "self" else ""


def binds_own_self(node: ast.AST) -> bool:
    """Return whether ``node`` binds its own ``self`` (a class, or a ``self`` arg)."""
    if isinstance(node, ast.ClassDef):
        return True
    if not isinstance(node, _FUNCTIONS):
        return False
    args = node.args
    return any(
        a.arg == "self" for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]
    )


def own_nodes(method: Method) -> Iterator[ast.AST]:
    """Yield the nodes inside ``method`` that share its ``self``.

    A closure shares it; a nested class, or a nested function or lambda with
    a ``self`` parameter of its own, has another receiver and is left out.
    """
    pending: list[ast.AST] = list(ast.iter_child_nodes(method))
    while pending:
        node = pending.pop()
        if binds_own_self(node):
            continue
        yield node
        pending.extend(ast.iter_child_nodes(node))
