"""Say which names of a method are its instance and class, and how far each reaches."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from .astnames import Method

type _Function = Method | ast.Lambda

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_NAMED = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.ExceptHandler,
    ast.MatchAs,
    ast.MatchStar,
)


class MethodScope:
    """The names of one method and their reach into the scopes nested in it.

    A nested function or lambda that binds a name itself, and everything inside
    its body, is out of that name's reach. It binds the name by taking a
    parameter of that name, unless the parameter defaults to the name itself
    (``self=self``), or by assigning it without declaring it ``nonlocal``. A
    class body closes over the method's locals, so it is within reach.
    """

    _method: Method

    def __new__(cls, method: Method) -> Self:
        """Read the names of ``method``."""
        self = super().__new__(cls)
        self._method = method
        return self

    @property
    def receiver(self) -> str | None:
        """Return the name of the instance, if the method has one."""
        if self._method.name == "__new__":
            return self._allocated()
        if self._is_decorated("staticmethod") or self._is_decorated("classmethod"):
            return None
        return self._first_parameter()

    @property
    def class_parameter(self) -> str | None:
        """Return the parameter that is the class, if the method has one."""
        if self._method.name != "__new__" and not self._is_decorated("classmethod"):
            return None
        return self._first_parameter()

    def body_nodes(self, name: str) -> Iterator[ast.AST]:
        """Yield the nodes of the body where ``name`` keeps its meaning."""
        return self._reach(name, self._method.body)

    def nodes(self, name: str) -> Iterator[ast.AST]:
        """Yield the nodes of the whole method where ``name`` keeps its meaning."""
        return self._reach(name, ast.iter_child_nodes(self._method))

    def _is_decorated(self, decorator: str) -> bool:
        return any(
            isinstance(d, ast.Name) and d.id == decorator
            for d in self._method.decorator_list
        )

    def _first_parameter(self) -> str | None:
        args = self._method.args.posonlyargs + self._method.args.args
        return args[0].arg if args else None

    def _allocated(self) -> str:
        """Return the local a ``__new__`` binds to ``....__new__(cls)``.

        The method's own allocation comes first. One made only in a nested
        factory names the instance when the method assigns that name too.
        """
        names = [
            name
            for node in ast.walk(self._method)
            if (name := self._allocation(node)) is not None
        ]
        return next(filter(self._assigns, names), "self")

    def _assigns(self, name: str) -> bool:
        """Return whether the method's own scope assigns name."""
        return any(self._bound(node) == name for node in self.body_nodes(name))

    @staticmethod
    def _allocation(node: ast.AST) -> str | None:
        """Return the local ``node`` assigns a ``....__new__(...)`` call to."""
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute)
            and node.value.func.attr == "__new__"
            and isinstance(node.targets[0], ast.Name)
        ):
            return node.targets[0].id
        return None

    @classmethod
    def _reach(cls, name: str, roots: Iterable[ast.AST]) -> Iterator[ast.AST]:
        stack = list(roots)
        while stack:
            node = stack.pop()
            if isinstance(node, _FUNCTIONS) and cls._is_bound_by(node, name):
                # Decorators, defaults and annotations run outside the body.
                body = cls._body(node)
                stack.extend(c for c in ast.iter_child_nodes(node) if c not in body)
            else:
                yield node
                stack.extend(ast.iter_child_nodes(node))

    @classmethod
    def _is_bound_by(cls, function: _Function, name: str) -> bool:
        return cls._is_parameter(function.args, name) or cls._is_assigned(
            function, name
        )

    @classmethod
    def _is_parameter(cls, args: ast.arguments, name: str) -> bool:
        """Return whether a parameter takes ``name`` over from the method."""
        positional = args.posonlyargs + args.args
        parameters = [*positional, *args.kwonlyargs, args.vararg, args.kwarg]
        unset = [None] * (len(positional) - len(args.defaults))
        defaults = [*unset, *args.defaults, *args.kw_defaults, None, None]
        return any(
            p is not None
            and p.arg == name
            and not (isinstance(default, ast.Name) and default.id == name)
            for p, default in zip(parameters, defaults, strict=True)
        )

    @classmethod
    def _is_assigned(cls, function: _Function, name: str) -> bool:
        """Return whether the function's own body makes ``name`` its local."""
        own = list(cls._own_nodes(function))
        if any(isinstance(n, ast.Nonlocal) and name in n.names for n in own):
            return False
        return any(cls._bound(n) == name for n in own)

    @classmethod
    def _own_nodes(cls, function: _Function) -> Iterator[ast.AST]:
        """Yield the nodes of the function's body that share its local names."""
        stack: list[ast.AST] = list(cls._body(function))
        while stack:
            node = stack.pop()
            yield node
            if isinstance(node, ast.comprehension):
                # The loop variable of a comprehension is its own.
                stack.extend((node.iter, *node.ifs))
            elif not isinstance(node, (*_FUNCTIONS, ast.ClassDef)):
                stack.extend(ast.iter_child_nodes(node))

    @staticmethod
    def _body(function: _Function) -> list[ast.stmt] | list[ast.expr]:
        if isinstance(function, ast.Lambda):
            return [function.body]
        return function.body

    @staticmethod
    def _bound(node: ast.AST) -> str | None:
        """Return the name ``node`` binds in its scope, if it binds one."""
        if isinstance(node, ast.Name):
            return None if isinstance(node.ctx, ast.Load) else node.id
        if isinstance(node, ast.alias):
            return node.asname or node.name.partition(".")[0]
        if isinstance(node, ast.MatchMapping):
            return node.rest
        # A ``def``, ``class``, ``except ... as`` or capture pattern.
        return node.name if isinstance(node, _NAMED) else None
