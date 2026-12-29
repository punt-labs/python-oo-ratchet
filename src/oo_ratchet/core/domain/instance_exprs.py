"""Which expressions of a class's methods are the instance they run on."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from .astnames import Method
from .namescope import NameScope
from .receiver import MethodScope

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["Receivers"]

type _Function = Method | ast.Lambda


class Receivers:
    """Which expressions of some methods are the instance they run on."""

    _names: frozenset[int]
    _reached: frozenset[int]

    def __new__(cls, methods: Iterable[_Function], owner: str) -> Self:
        """Follow the instance through each of ``methods`` of ``owner``."""
        self = super().__new__(cls)
        names: set[int] = set()
        reached: set[int] = set()
        for method in methods:
            scope = MethodScope(method, owner)
            for name in scope.instance_names:
                for node in NameScope(method).body_nodes(name):
                    reached.add(id(node))
                    if isinstance(node, ast.Name) and node.id == name:
                        names.add(id(node))
        self._names = frozenset(names)
        self._reached = frozenset(reached)
        return self

    @classmethod
    def of_class(cls, node: ast.ClassDef) -> Self:
        """Follow the instance through every method of ``node``.

        A method may sit under any statement of the class body. A lambda is
        one when it is bound to a name there or passed to ``property``. A
        nested class's methods are its own.
        """
        methods: list[_Function] = []
        stack: list[ast.AST] = list(node.body)
        while stack:
            item = stack.pop()
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.append(item)
            elif not isinstance(item, (ast.ClassDef, ast.Lambda)):
                methods.extend(cls._lambda_methods(item))
                stack.extend(ast.iter_child_nodes(item))
        return cls(methods, node.name)

    @staticmethod
    def _lambda_methods(item: ast.AST) -> list[ast.Lambda]:
        match item:
            case (
                ast.Assign(value=ast.Lambda() as bound)
                | ast.AnnAssign(value=ast.Lambda() as bound)
            ):
                return [bound]
            case ast.Call(func=ast.Name(id="property"), args=args, keywords=named):
                passed = [*args, *(k.value for k in named)]
                return [a for a in passed if isinstance(a, ast.Lambda)]
            case _:
                return []

    def __contains__(self, node: object) -> bool:
        """Return whether the expression ``node`` is the instance."""
        return id(node) in self._names

    def reaches(self, node: ast.AST) -> bool:
        """Return whether ``node`` runs where a method has its instance."""
        return id(node) in self._reached

    def field(self, node: ast.AST) -> str:
        """Return X when ``node`` is ``X`` of the instance, else ""."""
        if isinstance(node, ast.Attribute) and node.value in self:
            return node.attr
        return ""
