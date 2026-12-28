"""What the name a loop builds holds when the loop begins."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.receiver_bindings import receiver_binding_counts

from .module_names import top_names

if TYPE_CHECKING:
    from oo_ratchet.core.domain.declaration import Declaration

__all__ = ["rebound_names", "starts_empty"]

_EMPTY = {
    "[]": "list",
    "list()": "list",
    "{}": "dict",
    "dict()": "dict",
    "set()": "set",
}
"""Each empty value as written, with the kind of value it starts."""


def rebound_names(functions: list[Declaration]) -> list[set[str]]:
    """Return, for each of ``functions``, the names it or its module binds."""
    modules = {d.module.key: d.module for d in functions}
    tops = {key: top_names(module.tree) for key, module in modules.items()}
    return [tops[d.module.key] | set(receiver_binding_counts(d)) for d in functions]


def starts_empty(
    before: list[ast.stmt], name: str, kind: str, rebound: set[str]
) -> bool:
    """Return whether the last of ``before`` to mention ``name`` starts it.

    A ``list``, ``dict`` or ``set`` starts empty; a ``number`` starts at a
    constant, negative or not. ``list()``, ``dict()`` and ``set()`` are not
    the builtins when their name is among the ``rebound`` ones.
    """
    last = next((stmt for stmt in reversed(before) if _mentions(stmt, name)), None)
    match last:
        case (
            ast.Assign(targets=[ast.Name(id=bound)], value=value)
            | ast.AnnAssign(target=ast.Name(id=bound), value=ast.expr() as value)
        ):
            return bound == name and _start(value, rebound) == kind
        case _:
            return False


def _mentions(stmt: ast.stmt, name: str) -> bool:
    """Return whether ``stmt`` names ``name``."""
    return any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(stmt))


def _start(value: ast.expr, rebound: set[str]) -> str:
    """Return the kind of value that starts at ``value``, else ""."""
    number = value
    if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
        number = value.operand
    if isinstance(number, ast.Constant) and type(number.value) in (int, float):
        return "number"
    if isinstance(value, ast.Call) and ast.unparse(value.func) in rebound:
        return ""
    return _EMPTY.get(ast.unparse(value), "")
