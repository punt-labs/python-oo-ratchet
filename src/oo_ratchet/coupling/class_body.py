"""What a class body defines: its methods, and the fields the class stores."""

from __future__ import annotations

import ast
from typing import Self

from oo_ratchet.core.domain.astnames import Method

from .receivers import binds_own_self, self_field

_METHOD_WRAPPERS = frozenset(
    {"staticmethod", "classmethod", "property", "cached_property", "partialmethod"}
)
"""Wrappers whose result, bound in the class body, is a method, not data."""


def bare_names(nodes: list[ast.expr]) -> list[str]:
    """Return the identifiers among ``nodes`` that are bare names."""
    return [node.id for node in nodes if isinstance(node, ast.Name)]


class ClassBody:
    """The names one class body binds, read in order, each a method or data.

    A later binding replaces an earlier one, ``del`` unbinds, and the last
    ``__slots__`` binding names the slots. Every ``def`` of the body is a
    method from the start.
    """

    _defs: list[Method]
    _bases: frozenset[str]
    _data: set[str]
    _methods: set[str]
    _slots: set[str]

    def __new__(cls, node: ast.ClassDef) -> Self:
        """Read the body of ``node``."""
        self = super().__new__(cls)
        self._defs = [
            item
            for item in node.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        self._bases = frozenset(bare_names(node.bases))
        self._data = set()
        self._methods = {item.name for item in self._defs}
        self._slots = set()
        for item in node.body:
            self._read(item)
        return self

    @property
    def defs(self) -> list[Method]:
        """Return the methods the body defines, in order."""
        return list(self._defs)

    def stored_fields(self) -> set[str]:
        """Return the attributes the class stores: data, never a method.

        A name assigned on ``self`` in any method, or bound to data by the
        class body, ``__slots__`` included; a name that ends up bound to a
        method -- a ``def``, an alias of one, or a wrapper of one -- is not
        data.
        """
        assigned = {name for item in self._defs for name in _own_stores(item)}
        return (assigned | self._data | self._slots) - self._methods

    def _read(self, item: ast.stmt) -> None:
        """Take in one statement; a bare annotation (``x: T``) binds nothing."""
        if isinstance(item, ast.Delete):
            self._unbind(set(bare_names(item.targets)))
        elif isinstance(item, ast.Assign):
            self._bind(set(bare_names(item.targets)), item.value)
        elif isinstance(item, ast.AnnAssign) and item.value is not None:
            self._bind(set(bare_names([item.target])), item.value)

    def _unbind(self, names: set[str]) -> None:
        self._data -= names
        self._methods -= names
        if "__slots__" in names:
            self._slots = set()

    def _bind(self, names: set[str], value: ast.expr) -> None:
        if "__slots__" in names:
            self._slots = _slot_names(value)
        if self._is_method(value):
            self._data -= names
            self._methods |= names
        else:
            self._data |= names
            self._methods -= names

    def _is_method(self, value: ast.expr) -> bool:
        """Return whether ``value`` names, wraps or builds a method of the class.

        ``execute = run`` (or an alias of an alias) names one; ``Base.run`` names
        a base class's; a call taking one as an argument
        (``singledispatchmethod(f)``, ``lru_cache(maxsize=None)(f)``) or a known
        method wrapper builds one. ``functools.partial(f, ...)`` builds a plain
        callable object: data.
        """
        if isinstance(value, ast.Name):
            return value.id in self._methods
        if isinstance(value, ast.Attribute):
            return isinstance(value.value, ast.Name) and value.value.id in self._bases
        return isinstance(value, ast.Call) and self._builds_method(value)

    def _builds_method(self, call: ast.Call) -> bool:
        """Return whether a class-body call builds a method (see ``_is_method``)."""
        func = call.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name == "partial":
            return False
        wraps = not self._methods.isdisjoint(bare_names(call.args))
        nested = isinstance(func, ast.Call) and self._builds_method(func)
        return name in _METHOD_WRAPPERS or wraps or nested


def _slot_names(value: ast.expr) -> set[str]:
    """Return the names a ``__slots__`` value lists: a string, sequence or dict."""
    if isinstance(value, ast.Dict):
        elts: list[ast.expr | None] = list(value.keys)
    elif isinstance(value, (ast.Tuple, ast.List, ast.Set)):
        elts = list(value.elts)
    else:
        elts = [value]
    return {
        e.value
        for e in elts
        if isinstance(e, ast.Constant) and isinstance(e.value, str)
    }


def _own_stores(method: Method) -> set[str]:
    """Return the names ``method`` assigns on its own ``self``.

    A closure shares the method's ``self``; a nested class, or a nested
    function or lambda with a ``self`` parameter of its own, has another
    receiver and is not searched. A bare annotation ``self.x: T`` writes
    nothing.
    """
    stores: set[str] = set()
    pending: list[ast.AST] = list(ast.iter_child_nodes(method))
    while pending:
        node = pending.pop()
        if binds_own_self(node) or (
            isinstance(node, ast.AnnAssign) and node.value is None
        ):
            continue
        if isinstance(getattr(node, "ctx", None), ast.Store):
            stores.add(self_field(node))
        pending.extend(ast.iter_child_nodes(node))
    return stores - {""}
