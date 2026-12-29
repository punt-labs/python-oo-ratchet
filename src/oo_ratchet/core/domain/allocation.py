"""Which assignments of a constructor hold a new instance of its class."""

from __future__ import annotations

import ast
from itertools import chain
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Container, Iterator

    from .astnames import Method

__all__ = ["Allocations"]

type _Binding = ast.Assign | ast.AnnAssign | ast.NamedExpr

_BINDINGS = (ast.Assign, ast.AnnAssign, ast.NamedExpr)


class Allocations:
    """The new instances one ``__new__`` or class method assigns to names.

    A new instance is ``cls(...)`` or a ``__new__`` call. In the method's own
    scope, a ``__new__`` call on a name the method does not bind builds some
    other class. A nested factory's call is taken as it stands.
    """

    _class_parameter: str | None
    _bound: frozenset[str | None]

    def __new__(cls, class_parameter: str | None, bound: frozenset[str | None]) -> Self:
        """Read for a method with this class parameter that binds ``bound``."""
        self = super().__new__(cls)
        self._class_parameter = class_parameter
        self._bound = bound
        return self

    def names(self, method: Method, own: Container[int]) -> set[str]:
        """Return the names ``method`` assigns a new instance.

        ``own`` holds the ids of the nodes in the method's own scope.
        """
        bindings = (n for n in ast.walk(method) if isinstance(n, _BINDINGS))
        built = (n for n in bindings if self._holds_new(n, nested=id(n) not in own))
        targets = chain.from_iterable(map(self._targets, built))
        return {t.id for t in targets if isinstance(t, ast.Name)}

    @classmethod
    def unwrapped(cls, value: ast.expr) -> Iterator[ast.expr]:
        """Yield what ``value`` may be: a branch, a cast or a binding opened."""
        match value:
            case ast.IfExp(body=body, orelse=orelse):
                parts = [body, orelse]
            case ast.BoolOp(values=parts):
                pass
            case (
                ast.NamedExpr(value=inner)
                | ast.Call(func=ast.Name(id="cast"), args=[_, inner])
                | ast.Call(
                    func=ast.Attribute(value=ast.Name(id="typing"), attr="cast"),
                    args=[_, inner],
                )
            ):
                parts = [inner]
            case _:
                return iter((value,))
        return chain.from_iterable(map(cls.unwrapped, parts))

    @staticmethod
    def _targets(node: _Binding) -> list[ast.expr]:
        return node.targets if isinstance(node, ast.Assign) else [node.target]

    def _holds_new(self, node: _Binding, *, nested: bool) -> bool:
        if node.value is None:
            return False
        return any(self._builds(v, nested=nested) for v in self.unwrapped(node.value))

    def _builds(self, value: ast.expr, *, nested: bool) -> bool:
        match value:
            case ast.Call(func=ast.Name(id=name)):
                return name == self._class_parameter
            case ast.Call(
                func=ast.Attribute(attr="__new__"), args=[ast.Name(id=of), *_]
            ):
                return nested or of in self._bound
            case ast.Call(func=ast.Attribute(attr="__new__")):
                return True
            case _:
                return False
