"""What the layers gate reports about a whole package, from its edge extractor."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.layer_config import LayerConfig
from oo_ratchet.core.domain.layer_edges import Edge, Violation
from oo_ratchet.core.domain.layer_imports import LayerImports
from oo_ratchet.core.domain.layer_violations import LayerViolations
from oo_ratchet.core.domain.modules import Module
from oo_ratchet.layers.io_sites import io_names

from .strict import StrictViolations

if TYPE_CHECKING:
    from oo_ratchet.core.domain.io_libraries import IoLibraries
    from oo_ratchet.core.domain.layer_config import LayerConfig
    from oo_ratchet.core.domain.layer_violations import Site
    from oo_ratchet.core.domain.modules import Module, ModuleIndex


class _ModuleViolations:
    """Edges a module's layer refuses, plus the IO modules a domain module imports.

    An IO import is an edge from the domain module to the IO module (a bare
    ``open`` or ``builtins.open`` call is an edge to ``builtins.open``), classed
    as layer ``io``. It applies to the fixed four-layer form only: declared
    layers have no domain.
    """

    _found: LayerViolations
    _config: LayerConfig
    _io: IoLibraries

    def __new__(
        cls, found: LayerViolations, config: LayerConfig, names: frozenset[str]
    ) -> Self:
        """Bind the violation finder, the layer table and the modules' names."""
        self = super().__new__(cls)
        self._found = found
        self._config = config
        self._io = config.io.outside(names)
        return self

    def of(self, module: Module) -> set[Violation]:
        """Return the violating edges of ``module``; none if no layer claims it."""
        name = self._found.name(module)
        source = self._config.layer(name)
        if source is None:
            return set()
        edges = {
            Violation(Edge(name, target), source, imported)
            for _, _, target, imported in self._found.refused(module, source)
        }
        if self._config.ORDERED and source == "domain":
            edges.update(
                Violation(Edge(name, io), source, "io")
                for io in io_names(module, self._io)
            )
        return edges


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
        per_module = _ModuleViolations(
            self._found, self._config, LayerImports(self._index).names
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
