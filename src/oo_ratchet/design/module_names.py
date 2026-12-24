"""The names a module defines and imports."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.scopes import bound_names, module_nodes

if TYPE_CHECKING:
    from oo_ratchet.core.domain.modules import Module

__all__ = ["ModuleNames"]

_IMPORTS = (ast.Import, ast.ImportFrom)


def _own_nodes(node: ast.stmt) -> list[ast.AST]:
    """Return the nodes of ``node`` in the scope of its module.

    A comprehension keeps its variable to itself.
    """
    every = module_nodes(ast.Module([node], []))
    targets = [part.target for part in every if isinstance(part, ast.comprehension)]
    inner = {id(part) for target in targets for part in ast.walk(target)}
    return [part for part in every if id(part) not in inner]


def _names(stmt: ast.stmt, skipped: set[int], *, imported: bool) -> set[str]:
    """Return the names ``stmt`` imports, or those it defines."""
    nodes = [node for node in _own_nodes(stmt) if id(node) not in skipped]
    held = [node for node in nodes if isinstance(node, _IMPORTS) == imported]
    return {name for node in held for name in bound_names(node)} - {"__all__"}


class ModuleNames:
    """Compare what the names of two modules mean, to make them one module."""

    _text: dict[str, str | None]
    """The source of the statement that defines each name."""
    _imported: set[str]

    def __new__(cls, module: Module, skipped: set[int]) -> Self:
        """Read ``module``, but for the imports whose ids are in ``skipped``.

        ``__all__`` is left out: two lists become one.
        """
        self = super().__new__(cls)
        body = module.tree.body
        self._text = {
            name: ast.get_source_segment(module.text, stmt)
            for stmt in body
            for name in _names(stmt, skipped, imported=False)
        }
        self._imported = set().union(
            *(_names(stmt, skipped, imported=True) for stmt in body)
        )
        return self

    def clash(self, other: ModuleNames) -> bool:
        """Return whether a name one of the two defines differs in the other."""
        mine, theirs = self._text.keys(), other._text.keys()
        return bool(mine & other._imported or theirs & self._imported) or any(
            self._text[name] != other._text[name] for name in mine & theirs
        )
