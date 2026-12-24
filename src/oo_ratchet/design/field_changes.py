"""Whether a method changes a field of the object it is called on."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from oo_ratchet.core.domain.astnames import Method

__all__ = ["changes_a_field"]

_MUTATORS = frozenset(
    {
        "add",
        "append",
        "clear",
        "discard",
        "extend",
        "insert",
        "pop",
        "popitem",
        "remove",
        "reverse",
        "setdefault",
        "sort",
        "update",
    }
)
_SETTERS = frozenset({"setattr", "delattr"})
_SELF_SETTERS = frozenset({"__setattr__", "__delattr__"})
_SELF = frozenset({"self"})


def changes_a_field(method: Method) -> bool:
    """Return whether ``method`` changes a field of ``self``.

    It does when it assigns or deletes ``self.<field>`` or an item of it,
    sets one through ``setattr``, calls a method of a field and drops the
    result (``self._seen.add(x)``), or calls one that changes its receiver
    (``self._items.pop()``). A local bound to a field, as in
    ``rows = self._rows``, counts as that field.
    """
    nodes = list(ast.walk(method))
    held = _aliases(nodes)
    return any(_stores(n, held) or _calls(n, held) for n in nodes)


def _aliases(nodes: list[ast.AST]) -> frozenset[str]:
    """Return the local names ``nodes`` bind to a field: ``rows = self._rows``."""
    assigns = [n for n in nodes if isinstance(n, ast.Assign)]
    targets = [t for n in assigns if _is_field(n.value) for t in n.targets]
    return frozenset(t.id for t in targets if isinstance(t, ast.Name))


def _stores(node: ast.AST, held: frozenset[str]) -> bool:
    """Return whether ``node`` assigns or deletes a field or an item of one."""
    if not isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del)):
        return False
    if isinstance(node, ast.Subscript):
        return _is_state(node.value, held)
    return _is_field(node)


def _calls(node: ast.AST, held: frozenset[str]) -> bool:
    """Return whether ``node`` is a call that changes a field."""
    call = node.value if isinstance(node, ast.Expr) else node
    if not isinstance(call, ast.Call):
        return False
    if isinstance(call.func, ast.Name):
        target = next(iter(call.args), None)
        return call.func.id in _SETTERS and _is_held(target, _SELF)
    if not isinstance(call.func, ast.Attribute):
        return False
    return _mutates(call.func, held) or _drops(node, call.func, held)


def _mutates(func: ast.Attribute, held: frozenset[str]) -> bool:
    """Return whether the method ``func`` names changes ``self`` or a field."""
    if _is_held(func.value, _SELF):
        return func.attr in _SELF_SETTERS
    return func.attr in _MUTATORS and _is_state(func.value, held)


def _drops(node: ast.AST, func: ast.Attribute, held: frozenset[str]) -> bool:
    """Return whether ``node`` calls a method of a field and drops the result."""
    return isinstance(node, ast.Expr) and _is_state(func.value, held)


def _is_state(node: object, held: frozenset[str]) -> bool:
    """Return whether ``node`` is a field or a local bound to one."""
    return _is_field(node) or _is_held(node, held)


def _is_held(node: object, held: frozenset[str]) -> bool:
    """Return whether ``node`` is one of the names in ``held``."""
    return isinstance(node, ast.Name) and node.id in held


def _is_field(node: object) -> bool:
    """Return whether ``node`` is ``self.<name>``."""
    owner = node.value if isinstance(node, ast.Attribute) else None
    return isinstance(owner, ast.Name) and owner.id == "self"
