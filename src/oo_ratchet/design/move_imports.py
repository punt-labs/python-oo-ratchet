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
        for node in owner.module.tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                bound = [a for a in node.names if self._binds(a) in used]
                loaded = (resolver.internal_imports(_alone(node, a)) for a in bound)
                found.update(*loaded)
        modules = {key: self._index.get(key) for key in found}
        return {key: module for key, module in modules.items() if module is not None}

    def exceeds(self, target: Module, added: list[Module]) -> bool:
        """Return whether importing ``added`` takes ``target`` over its import limit.

        The limit is the coupling gate's default for the file, 10 for every
        module but ``__main__.py``. A module already over it is taken further
        over by any module it does not import yet.
        """
        held = self._resolver(target).internal_imports(target.tree)
        after = held | {module.key for module in added} - {target.key}
        limit = CouplingTargets().for_path(target.path.name).metric(_COUNT).target
        return len(after) > max(limit, len(held))

    @staticmethod
    def _binds(alias: ast.alias) -> str:
        """Return the name the import of ``alias`` binds."""
        return alias.asname or alias.name.split(".")[0]

    def _resolver(self, module: Module) -> ImportResolver:
        return ImportResolver(
            module.key,
            self._keys,
            self._index.package_name,
            is_package=module.is_package,
        )
