"""One scope, the names it binds and how far a name from outside reaches."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from .astnames import Method

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

__all__ = ["NameScope"]

type _Scope = Method | ast.Lambda | ast.ClassDef

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_SCOPES = (*_FUNCTIONS, ast.ClassDef)
_NAMED = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.ExceptHandler,
    ast.MatchAs,
    ast.MatchStar,
)


class NameScope:
    """A function, lambda or class body and the names it binds.

    A nested function or lambda takes a name over by having a parameter of that
    name, unless the parameter defaults to the name itself (``self=self``), or
    by assigning it without declaring it ``nonlocal``. Everything inside its
    body is then out of that name's reach. A class body takes a name over by
    assigning it; its methods still close over the name from outside.
    """

    _node: _Scope

    def __new__(cls, node: _Scope) -> Self:
        """Read the scope ``node`` opens."""
        self = super().__new__(cls)
        self._node = node
        return self

    def nodes(self, name: str) -> Iterator[ast.AST]:
        """Yield the nodes of the whole scope where ``name`` keeps its meaning."""
        return self._reach(name, ast.iter_child_nodes(self._node))

    def body_nodes(self, name: str) -> Iterator[ast.AST]:
        """Yield the nodes of the body where ``name`` keeps its meaning."""
        return self._reach(name, self._body)

    def own_nodes(self) -> Iterator[ast.AST]:
        """Yield the nodes of the body that share the scope's local names."""
        stack: list[ast.AST] = list(self._body)
        while stack:
            node = stack.pop()
            yield node
            if isinstance(node, ast.comprehension):
                # The loop variable of a comprehension is its own.
                stack.extend((node.iter, *node.ifs))
            elif not isinstance(node, _SCOPES):
                stack.extend(ast.iter_child_nodes(node))

    def takes_over(self, name: str) -> bool:
        """Return whether ``name`` means something of this scope's own inside it."""
        if not isinstance(self._node, ast.ClassDef) and self._takes(
            self._node.args, name
        ):
            return True
        own = list(self.own_nodes())
        if any(isinstance(n, ast.Nonlocal) and name in n.names for n in own):
            return False
        return any(self.bound(n) == name for n in own)

    @staticmethod
    def bound(node: ast.AST) -> str | None:
        """Return the name ``node`` binds in its scope, if it binds one."""
        if isinstance(node, ast.Name):
            return None if isinstance(node.ctx, ast.Load) else node.id
        if isinstance(node, ast.alias):
            return node.asname or node.name.partition(".")[0]
        if isinstance(node, ast.MatchMapping):
            return node.rest
        # A ``def``, ``class``, ``except ... as`` or capture pattern.
        return node.name if isinstance(node, _NAMED) else None

    @property
    def _body(self) -> list[ast.stmt] | list[ast.expr]:
        if isinstance(self._node, ast.Lambda):
            return [self._node.body]
        return self._node.body

    def _still_open(self) -> Iterator[ast.AST]:
        """Yield the parts of a scope that takes a name over which do not see it.

        Decorators, defaults, annotations and bases run outside the body, and
        the methods of a class body skip the class's own names.
        """
        hidden: list[ast.stmt] | list[ast.expr] = self._body
        if isinstance(self._node, ast.ClassDef):
            hidden = [c for c in self._node.body if not isinstance(c, _FUNCTIONS)]
        return (c for c in ast.iter_child_nodes(self._node) if c not in hidden)

    @classmethod
    def _reach(cls, name: str, roots: Iterable[ast.AST]) -> Iterator[ast.AST]:
        stack = list(roots)
        while stack:
            node = stack.pop()
            if isinstance(node, _SCOPES) and cls(node).takes_over(name):
                stack.extend(cls(node)._still_open())
            else:
                yield node
                stack.extend(ast.iter_child_nodes(node))

    @staticmethod
    def _takes(args: ast.arguments, name: str) -> bool:
        """Return whether a parameter takes ``name`` over from outside."""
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
