"""The package modules a function's move would make another module import."""

from __future__ import annotations

import ast
from typing import TYPE_CHECKING, Self

from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.coupling.thresholds import CouplingTargets

if TYPE_CHECKING:
    from oo_ratchet.core.domain.declaration import Declaration
    from oo_ratchet.core.domain.modules import Module, ModuleIndex

_COUNT = "efferent_coupling"


def _alone(node: ast.Import | ast.ImportFrom, alias: ast.alias) -> ast.Module:
    """Return a module holding the import ``node`` with ``alias`` as its only name."""
    if isinstance(node, ast.Import):
        return ast.Module([ast.Import([alias])], [])
    return ast.Module([ast.ImportFrom(node.module, [alias], node.level)], [])


def _limit(name: str) -> float:
    """Return the coupling gate's default import limit for the file ``name``."""
    return CouplingTargets().for_path(name).metric(_COUNT).target


class MoveImports:
    """Count a module's imports of the package's modules as the coupling gate does."""

    _index: ModuleIndex
    _keys: frozenset[str]

    def __new__(cls, index: ModuleIndex) -> Self:
        """Resolve imports against the modules of ``index``."""
        self = super().__new__(cls)
        self._index = index
        self._keys = frozenset(module.key for module in index.modules())
        return self

    def needed(self, owner: Declaration, names: list[ast.expr]) -> dict[str, Module]:
        """Return, by key, the modules ``names`` reach through the imports of ``owner``.

        These are the package modules loaded by each top-level import of the
        module of ``owner`` that binds one of ``names``: the function needs
        the same import wherever it moves.
        """
        used = {name.id for name in names if isinstance(name, ast.Name)}
        resolver = self._resolver(owner.module)
        found: set[str] = set()
        for one in self._binding(owner.module, used):
            found.update(resolver.internal_imports(one))
        modules = {key: self._index.get(key) for key in found}
        return {key: module for key, module in modules.items() if module is not None}

    def exceeds(self, target: Module, added: list[Module]) -> bool:
        """Return whether importing ``added`` takes ``target`` over its import limit.

        The limit is the coupling gate's default for the file, 10 for every
        module but ``__main__.py``. A module already over it is taken further
        over by any module it does not import yet.
        """
        held = self._held(target)
        after = held | {module.key for module in added} - {target.key}
        return len(after) > max(_limit(target.path.name), len(held))

    def _held(self, module: Module) -> set[str]:
        """Return the package modules ``module`` imports at its top level."""
        return self._resolver(module).internal_imports(module.tree)

    @staticmethod
    def _binding(module: Module, used: set[str]) -> list[ast.Module]:
        """Return, each alone, the top-level imports of ``module`` binding ``used``."""
        imports = (ast.Import, ast.ImportFrom)
        nodes = [node for node in module.tree.body if isinstance(node, imports)]
        return [
            _alone(node, alias)
            for node in nodes
            for alias in node.names
            if (alias.asname or alias.name.split(".")[0]) in used
        ]

    def _resolver(self, module: Module) -> ImportResolver:
        return ImportResolver(
            module.key,
            self._keys,
            self._index.package_name,
            is_package=module.is_package,
        )
