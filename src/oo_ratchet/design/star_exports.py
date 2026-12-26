"""The classes a star import of a module gives."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.scopes import bound_names, module_nodes

if TYPE_CHECKING:
    from collections.abc import Mapping

    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex
    from oo_ratchet.core.domain.project_types import ProjectTypes

__all__ = ["StarExports"]

_ALL = "__all__"


def _written(node: ast.stmt) -> ast.AST | None:
    """Return what ``node`` writes to, or what it calls."""
    if isinstance(node, ast.Assign):
        return node.targets[0]
    if isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        return node.target
    called = node.value if isinstance(node, ast.Expr) else None
    return called.func if isinstance(called, ast.Call) else None


def _names_all(node: ast.AST | None) -> bool:
    """Return whether ``node`` names ``__all__``."""
    parts = ast.walk(node) if node is not None else ()
    return any(isinstance(part, ast.Name) and part.id == _ALL for part in parts)


def _all_parts(tree: ast.Module) -> list[ast.AST]:
    """Return the nodes of the values ``tree`` gives ``__all__``."""
    lists = [node for node in tree.body if _names_all(_written(node))]
    return [part for node in lists for part in ast.walk(_value(node))]


def _value(node: ast.stmt) -> ast.AST:
    """Return what ``node`` writes: the value, or the arguments of its call."""
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return ast.List(node.value.args, ast.Load())
    return getattr(node, "value", None) or node


def _listed(tree: ast.Module) -> set[str] | None:
    """Return the names ``__all__`` lists, None when it is absent or computed."""
    parts = _all_parts(tree)
    if not parts or any(isinstance(part, (ast.Name, ast.Call)) for part in parts):
        return None
    return {str(part.value) for part in parts if isinstance(part, ast.Constant)}


def _is_given(name: str, listed: set[str] | None) -> bool:
    """Return whether a star import gives ``name``: all but private ones by default."""
    return not name.startswith("_") if listed is None else name in listed


def _starred(names: LayerImports, module: Module) -> list[str]:
    """Return the names of the modules ``module`` star-imports."""
    nodes = module_nodes(module.tree)
    imports = [node for node in nodes if isinstance(node, ast.ImportFrom)]
    return [names.base(module, n) for n in imports if n.names[0].name == "*"]


class _Starred:
    """One module that a star import names, and the classes it gives."""

    _bases: list[str]
    _listed: set[str] | None
    _held: dict[str, Declaration]

    def __new__(
        cls, module: Module, imports: LayerImports, types: ProjectTypes
    ) -> Self:
        """Hold the classes ``module`` gives that it defines or imports by name."""
        self = super().__new__(cls)
        self._bases = _starred(imports, module)
        self._listed = _listed(module.tree)
        self._held = {}
        names = {n for node in module_nodes(module.tree) for n in bound_names(node)}
        self._take({name: types.resolve(module, ast.Name(name)) for name in names})
        return self

    def classes(self) -> list[Declaration]:
        """Return the classes the module gives."""
        return list(self._held.values())

    def extend(self, every: dict[str, _Starred]) -> int:
        """Add what its own star imports give; return how many classes are new."""
        bases = [every[name] for name in self._bases if name in every]
        return sum(self._take(dict(base._held)) for base in bases)

    def _take(self, given: Mapping[str, Declaration | None]) -> int:
        """Add the classes of ``given`` the module gives on; return how many."""
        new = {
            name: owner
            for name, owner in given.items()
            if owner and name not in self._held and _is_given(name, self._listed)
        }
        self._held.update(new)
        return len(new)


class StarExports:
    """Follow star imports to the classes they give, as Python does.

    A module gives the names its ``__all__`` lists, its own and those it
    imports. Without the list, or when code computes it, it gives every public
    name.
    """

    _modules: dict[str, _Starred]
    """Each module a star import names, by its dotted name."""
    _bases: dict[str, list[str]]
    """The modules each module star-imports, by its dotted name."""

    def __new__(cls, index: ModuleIndex, types: ProjectTypes) -> Self:
        """Read the modules of ``index``; ``types`` finds the class a name means."""
        self = super().__new__(cls)
        imports = LayerImports(index)
        every = {imports.canonical_name(m): m for m in index.modules()}
        self._bases = {name: _starred(imports, m) for name, m in every.items()}
        named = {name for bases in self._bases.values() for name in bases}
        self._modules = {
            name: _Starred(every[name], imports, types)
            for name in sorted(named & every.keys())
        }
        grew = 1
        while grew:
            grew = sum(m.extend(self._modules) for m in self._modules.values())
        return self

    def taken(self, name: str) -> list[Declaration]:
        """Return the classes module ``name`` takes from its own star imports."""
        bases = self._bases.get(name, [])
        return [owner for base in bases for owner in self.of(base)]

    def of(self, name: str) -> list[Declaration]:
        """Return the classes ``from name import *`` gives."""
        found = self._modules.get(name)
        return found.classes() if found else []
