"""How a tree uses each class name: built and called on the spot, or otherwise."""

from __future__ import annotations

import ast
from collections import Counter
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["ClassUses"]


class ClassUses:
    """Count the uses of every name in a tree, by kind.

    A use is on the spot when the name is called and a method of the result is
    called once and nothing else is done with it: ``Name(...).method(...)``, or
    ``x = Name(...)`` where the one later mention of ``x`` in that function is
    ``x.method(...)``. The object does not outlive the call. Every other
    mention of the name (a kept instance, an annotation, an argument, a base
    class) is another use. Names are bare, so two classes of one name share
    their counts: a mention of either keeps both from reading as used only on
    the spot.
    """

    _SCOPES = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)

    _spot: Counter[str]
    _other: Counter[str]

    def __new__(cls, trees: Iterable[ast.Module]) -> Self:
        """Count the uses in ``trees``, the modules of one scan."""
        self = super().__new__(cls)
        self._spot = Counter()
        self._other = Counter()
        for tree in trees:
            self._read(tree)
        return self

    def only_on_the_spot(self, name: str) -> bool:
        """Return whether ``name`` is used, and only as ``name(...).method(...)``."""
        return self._spot[name] > 0 and self._other[name] == 0

    def _read(self, tree: ast.Module) -> None:
        nodes = list(ast.walk(tree))
        built = {id(callee) for callee in map(self._built, nodes) if callee is not None}
        for scope in nodes:
            if isinstance(scope, self._SCOPES):
                built |= self._bound_once(scope)
        for node in nodes:
            name = self._name(node)
            if name:
                (self._spot if id(node) in built else self._other)[name] += 1

    @staticmethod
    def _built(node: ast.AST) -> ast.expr | None:
        """Return the callee of the inner call of ``callee(...).method(...)``."""
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            return None
        inner = node.func.value
        return inner.func if isinstance(inner, ast.Call) else None

    @classmethod
    def _bound_once(cls, scope: ast.AST) -> set[int]:
        """Return the callees of ``x = callee(...)`` whose ``x`` is called once.

        ``x`` qualifies when ``scope`` mentions it once more, as the receiver
        of a method call.
        """
        nodes = list(ast.walk(scope))
        mentions = Counter(n.id for n in nodes if isinstance(n, ast.Name))
        called = Counter(
            n.func.value.id
            for n in nodes
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and isinstance(n.func.value, ast.Name)
        )
        return {
            id(node.value.func)
            for node in nodes
            if isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and len(node.targets) == 1
            and isinstance(target := node.targets[0], ast.Name)
            and mentions[target.id] == 2
            and called[target.id] == 1
        }

    @staticmethod
    def _name(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        return node.attr if isinstance(node, ast.Attribute) else ""
