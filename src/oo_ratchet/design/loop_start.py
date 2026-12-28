"""What the name a loop builds holds when the loop begins."""

from __future__ import annotations

import ast

__all__ = ["starts_empty"]

_EMPTY = {
    "[]": "list",
    "list()": "list",
    "{}": "dict",
    "dict()": "dict",
    "set()": "set",
}
"""Each empty value as written, with the kind of value it starts."""


def starts_empty(before: list[ast.stmt], name: str, kind: str) -> bool:
    """Return whether the last of ``before`` to mention ``name`` starts it.

    A ``list``, ``dict`` or ``set`` starts empty; a ``number`` starts at a
    constant, negative or not.
    """
    last = next((stmt for stmt in reversed(before) if _mentions(stmt, name)), None)
    match last:
        case (
            ast.Assign(targets=[ast.Name(id=bound)], value=value)
            | ast.AnnAssign(target=ast.Name(id=bound), value=ast.expr() as value)
        ):
            return bound == name and _start(value) == kind
        case _:
            return False


def _mentions(stmt: ast.stmt, name: str) -> bool:
    """Return whether ``stmt`` names ``name``."""
    return any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(stmt))


def _start(value: ast.expr) -> str:
    """Return the kind of value that starts at ``value``, else ""."""
    number = value
    if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
        number = value.operand
    if isinstance(number, ast.Constant) and type(number.value) in (int, float):
        return "number"
    return _EMPTY.get(ast.unparse(value), "")
