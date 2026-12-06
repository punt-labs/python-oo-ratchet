"""What the layers gate reports about a whole package, from its edge extractor."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from .module_violations import ModuleViolations
from .strict import StrictViolations

if TYPE_CHECKING:
    from oo_ratchet.core.domain.layer_config import LayerConfig
    from oo_ratchet.core.domain.layer_edges import Violation
    from oo_ratchet.core.domain.layer_violations import Site
    from oo_ratchet.core.domain.modules import Module, ModuleIndex


class PackageEdges:
    """The refused edges, unplaced modules and unresolvable imports of a package."""

    _found: StrictViolations
    _index: ModuleIndex
    _config: LayerConfig

    def __new__(cls, index: ModuleIndex, config: LayerConfig) -> Self:
        """Bind the index and layer table, and build the edge extractor."""
        self = super().__new__(cls)
        self._found = StrictViolations(index, config)
        self._index = index
        self._config = config
        return self

    def names(self) -> list[str]:
        """Return the dotted name each module is classified by, sorted."""
        return sorted(self._found.name(m) for m in self._index.modules())

    def targets(self, module: Module) -> list[tuple[Site, str, str]]:
        """Return ``(site, symbol, target module)`` for each edge of ``module``."""
        return self._found.targets(module)

    def violations(self) -> list[Violation]:
        """Return every refused edge, one per source and target module."""
        per_module = ModuleViolations(
            self._found, self._config, self._index.package_name
        )
        merged: set[Violation] = set()
        merged.update(*(per_module.of(m) for m in self._index.modules()))
        return sorted(merged)

    def unassigned(self) -> list[str]:
        """Return the non-root modules that match no layer."""
        names = (self._found.name(m) for m in self._index.modules())
        return sorted(n for n in names if "." in n and self._config.layer(n) is None)

    def unresolvable(self) -> list[tuple[str, str, str]]:
        """Return ``(module, path:line, target)`` per import climbing past the root."""
        found: list[tuple[str, str, str]] = []
        for module in self._index.modules():
            name = self._found.name(module)
            parts = name.split(".")
            depth = len(parts) if module.is_package else len(parts) - 1
            found.extend((name, site, to) for site, to in module.climbing(depth))
        return sorted(found)
