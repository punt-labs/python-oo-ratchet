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
    result (``self._seen.add(x)``, awaited or not), hands a field to a function
    and drops the result (``heappush(self._heap, x)``), or calls a method that
    changes its receiver (``self._items.pop()``). A part of a field, as in
    ``self._graph[a][b] = v``, and a local bound to a field, as in
    ``rows = self._rows``, count as that field.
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
    """Return whether ``node`` assigns or deletes a field or a part of one."""
    if not isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del)):
        return False
    if _is_field(node):
        return True
    part = isinstance(node, (ast.Subscript, ast.Attribute))
    return part and _is_state(getattr(node, "value", None), held)


def _calls(node: ast.AST, held: frozenset[str]) -> bool:
    """Return whether ``node`` is a call that changes a field."""
    call = _call_of(node)
    if call is None:
        return False
    if isinstance(node, ast.Expr) and _drops(call, held):
        return True
    return _sets(call) or _mutates(call.func, held)


def _call_of(node: ast.AST) -> ast.Call | None:
    """Return the call ``node`` makes, awaited or not, as a statement or a value."""
    value = node.value if isinstance(node, ast.Expr) else node
    inner = value.value if isinstance(value, ast.Await) else value
    return inner if isinstance(inner, ast.Call) else None


def _drops(call: ast.Call, held: frozenset[str]) -> bool:
    """Return whether ``call``, its result dropped, works on a field.

    It does when it calls a method of a field (``self._seen.add(x)``) or hands
    a field to a function (``heappush(self._heap, x)``).
    """
    receiver = getattr(call.func, "value", None)
    return any(_is_state(n, held) for n in (receiver, *call.args))


def _sets(call: ast.Call) -> bool:
    """Return whether ``call`` is ``setattr(self, ...)`` or ``delattr(self, ...)``."""
    named = isinstance(call.func, ast.Name) and call.func.id in _SETTERS
    return named and _is_held(next(iter(call.args), None), _SELF)


def _mutates(func: ast.expr, held: frozenset[str]) -> bool:
    """Return whether the method ``func`` names changes ``self`` or a field."""
    if not isinstance(func, ast.Attribute):
        return False
    if _is_held(func.value, _SELF):
        return func.attr in _SELF_SETTERS
    return func.attr in _MUTATORS and _is_state(func.value, held)


def _is_state(node: object, held: frozenset[str]) -> bool:
    """Return whether ``node`` is a field, a local bound to one, or a part of either.

    ``self._graph[a]`` and ``self._policy.rates`` are parts of a field.
    """
    while isinstance(node, (ast.Subscript, ast.Attribute)) and not _is_field(node):
        node = node.value
    return _is_field(node) or _is_held(node, held)


def _is_held(node: object, held: frozenset[str]) -> bool:
    """Return whether ``node`` is one of the names in ``held``."""
    return isinstance(node, ast.Name) and node.id in held


def _is_field(node: object) -> bool:
    """Return whether ``node`` is ``self.<name>``."""
    owner = node.value if isinstance(node, ast.Attribute) else None
    return isinstance(owner, ast.Name) and owner.id == "self"
