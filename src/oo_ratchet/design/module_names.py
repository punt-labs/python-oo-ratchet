"""The names a module defines and imports."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.scopes import bound_names, module_nodes

if TYPE_CHECKING:
    from oo_ratchet.core.domain.modules import Module

__all__ = ["ModuleNames", "top_names"]

_IMPORTS = (ast.Import, ast.ImportFrom)


def _own_nodes(node: ast.stmt) -> list[ast.AST]:
    """Return the nodes of ``node`` in the scope of its module.

    A comprehension keeps its variable to itself.
    """
    every = module_nodes(ast.Module([node], []))
    targets = [part.target for part in every if isinstance(part, ast.comprehension)]
    inner = {id(part) for target in targets for part in ast.walk(target)}
    return [part for part in every if id(part) not in inner]


def top_names(tree: ast.Module) -> set[str]:
    """Return the names ``tree`` binds at its top level."""
    return {
        name
        for stmt in tree.body
        for node in _own_nodes(stmt)
        for name in bound_names(node)
    }


def _names(nodes: list[ast.AST]) -> set[str]:
    return {name for node in nodes for name in bound_names(node)} - {"__all__"}


class ModuleNames:
    """Compare what the names of two modules mean, to make them one module."""

    _bound: dict[str, list[ast.stmt]]
    """The statements that define or import each name."""
    _defined: set[str]
    """The names the module gives a meaning of its own, not only an import."""

    def __new__(cls, module: Module, skipped: set[int]) -> Self:
        """Read ``module``, but for the imports whose ids are in ``skipped``.

        ``__all__`` is left out: two lists become one.
        """
        self = super().__new__(cls)
        self._bound = {}
        self._defined = set()
        for stmt in module.tree.body:
            nodes = [node for node in _own_nodes(stmt) if id(node) not in skipped]
            self._defined |= _names([n for n in nodes if not isinstance(n, _IMPORTS)])
            for name in _names(nodes):
                self._bound.setdefault(name, []).append(stmt)
        return self

    def clash(self, other: ModuleNames) -> bool:
        """Return whether a name one of the two defines differs in the other."""
        shared = self._bound.keys() & other._bound.keys()
        names = shared & (self._defined | other._defined)
        return any(self._code(name) != other._code(name) for name in names)

    def _code(self, name: str) -> list[str]:
        """Return the code that gives ``name`` its meaning, layout left out."""
        return [ast.dump(stmt) for stmt in self._bound[name]]
