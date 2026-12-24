"""The classes a star import of a module gives."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.scopes import bound_names, module_nodes

if TYPE_CHECKING:
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["StarExports"]

_ALL = "__all__"


def _listed(tree: ast.Module) -> set[str] | None:
    """Return the names ``__all__`` lists, None when it is absent or computed."""
    written = [stmt for stmt in tree.body if ast.unparse(stmt).startswith(_ALL)]
    parts = [part for stmt in written for part in ast.walk(stmt)]
    names = {part.id for part in parts if isinstance(part, ast.Name)}
    return _strings(parts) if names == {_ALL} else None


def _strings(nodes: list[ast.AST]) -> set[str]:
    values = [node.value for node in nodes if isinstance(node, ast.Constant)]
    return {value for value in values if isinstance(value, str)}


def _is_given(name: str, listed: set[str] | None) -> bool:
    """Return whether a star import gives ``name``: all but private ones by default."""
    return not name.startswith("_") if listed is None else name in listed


class StarExports:
    """Follow star imports to the classes they give, as Python does.

    A module gives the names its ``__all__`` lists, its own and those it
    imports. Without the list, or when code computes it, it gives every public
    name.
    """

    _types: ProjectTypes
    _names: LayerImports
    _sources: dict[str, Module]
    """The modules by the dotted name an import gives them."""

    def __new__(cls, index: ModuleIndex, types: ProjectTypes) -> Self:
        """Read the modules of ``index``; ``types`` finds the class a name means."""
        self = super().__new__(cls)
        self._types = types
        self._names = LayerImports(index)
        self._sources = {self._names.canonical_name(m): m for m in index.modules()}
        return self

    def of(
        self, name: str, seen: frozenset[str] = frozenset()
    ) -> dict[str, Declaration]:
        """Return the classes ``from name import *`` gives, by the name each gets.

        ``seen`` holds the modules whose star imports led here.
        """
        module = self._sources.get(name)
        if module is None or name in seen:
            return {}
        found: dict[str, Declaration] = {}
        for base in self._starred(module):
            found.update(self.of(base, seen | {name}))
        found.update(self._bound(module))
        listed = _listed(module.tree)
        return {bound: o for bound, o in found.items() if _is_given(bound, listed)}

    def _bound(self, module: Module) -> dict[str, Declaration]:
        """Return the classes ``module`` defines or imports by name."""
        names = {n for node in module_nodes(module.tree) for n in bound_names(node)}
        found = {n: self._types.resolve(module, ast.Name(n)) for n in names}
        return {name: owner for name, owner in found.items() if owner is not None}

    def _starred(self, module: Module) -> list[str]:
        """Return the names of the modules ``module`` star-imports."""
        nodes = module_nodes(module.tree)
        imports = [node for node in nodes if isinstance(node, ast.ImportFrom)]
        return [
            self._names.base(module, node)
            for node in imports
            if node.names[0].name == "*"
        ]
