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
    """What one constructor binds a new instance of its class to.

    A new instance is a call of the class, by its name or the parameter that
    is it, or a ``__new__`` call. In the method's own scope, a ``__new__``
    call on a name the method does not bind builds some other class. A
    nested factory's call is taken as it stands.
    """

    _classes: frozenset[str]
    _bound: frozenset[str | None]

    def __new__(cls, classes: frozenset[str], bound: frozenset[str | None]) -> Self:
        """Read for a method that calls its class ``classes`` and binds ``bound``."""
        self = super().__new__(cls)
        self._classes = classes
        self._bound = bound
        return self

    def targets(self, method: Method, own: Container[int]) -> Iterator[ast.expr]:
        """Yield each target ``method`` binds a new instance to.

        ``own`` holds the ids of the nodes in the method's own scope.
        """
        for node in ast.walk(method):
            if isinstance(node, _BINDINGS) and node.value is not None:
                nested = id(node) not in own
                for target in self._targets(node):
                    yield from self._matched(target, node.value, nested=nested)

    @classmethod
    def unwrapped(cls, value: ast.expr) -> Iterator[ast.expr]:
        """Yield what ``value`` may be: a branch, a cast or a binding opened."""
        match value:
            case ast.IfExp(body=body, orelse=orelse):
                return chain(cls.unwrapped(body), cls.unwrapped(orelse))
            case ast.BoolOp(values=parts):
                return chain.from_iterable(map(cls.unwrapped, parts))
            case (
                ast.NamedExpr(value=inner)
                | ast.Call(func=ast.Name(id="cast"), args=[_, inner])
                | ast.Call(
                    func=ast.Attribute(value=ast.Name(id="typing"), attr="cast"),
                    args=[_, inner],
                )
            ):
                return cls.unwrapped(inner)
            case _:
                return iter((value,))

    @staticmethod
    def _targets(node: _Binding) -> list[ast.expr]:
        return node.targets if isinstance(node, ast.Assign) else [node.target]

    def _matched(
        self, target: ast.expr, value: ast.expr, *, nested: bool
    ) -> Iterator[ast.expr]:
        """Yield the parts of ``target`` that ``value`` gives a new instance."""
        for found in self.unwrapped(value):
            if (
                isinstance(target, (ast.Tuple, ast.List))
                and isinstance(found, (ast.Tuple, ast.List))
                and len(target.elts) == len(found.elts)
            ):
                for part, given in zip(target.elts, found.elts, strict=True):
                    yield from self._matched(part, given, nested=nested)
            elif self._builds(found, nested=nested):
                yield target

    def _builds(self, value: ast.expr, *, nested: bool) -> bool:
        match value:
            case ast.Call(func=ast.Name(id=name)):
                return name in self._classes
            case ast.Call(
                func=ast.Attribute(attr="__new__"), args=[ast.Name(id=of), *_]
            ):
                return nested or of in self._bound
            case ast.Call(func=ast.Attribute(attr="__new__")):
                return True
            case _:
                return False
