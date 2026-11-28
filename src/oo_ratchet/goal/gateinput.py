"""The gauges of the goal command: each reads one check's gaps from a scan."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.layers.package_edges import PackageEdges

if TYPE_CHECKING:
    from oo_ratchet.core.application.sourceports import SourceTree
    from oo_ratchet.layers.scan import LayerScan


class LayersGauge:
    """The layers check as gaps: refused imports, IO imports, unplaced modules."""

    CHECK = "layers"

    _scan: LayerScan
    _src: SourceTree

    def __new__(cls, scan: LayerScan, src: SourceTree) -> Self:
        self = super().__new__(cls)
        self._scan = scan
        self._src = src
        return self

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        return self.CHECK

    def gaps(self) -> tuple[Gap, ...]:
        """Return a gap for each problem the layers gate fails a scan on."""
        return (
            *self._edges(),
            *self._unplaced(),
            *self._climbing(),
            *self._empty(),
        )

    def rings(self) -> dict[str, str]:
        """Return the layer of each module a layer claims."""
        return {m: r for m, r in self._scan.rings().items() if r is not None}

    def modules(self) -> frozenset[str]:
        """Return every scanned module."""
        return frozenset(self._scan.modules)

    def _edges(self) -> tuple[Gap, ...]:
        io = self._scan.io_edges
        return tuple(
            Gap(
                self.CHECK,
                "io-edge" if v.edge in io else "layer-edge",
                v.edge.source,
                v.edge.target,
                0,
                str(v),
            )
            for v in self._scan.violations
        )

    def _unplaced(self) -> tuple[Gap, ...]:
        return tuple(
            Gap(self.CHECK, "unassigned-module", m, "", 0, f"no layer claims {m}")
            for m in self._scan.unassigned
        )

    def _climbing(self) -> tuple[Gap, ...]:
        return tuple(
            Gap(self.CHECK, "unresolvable-import", module, target, 0, site)
            for module, site, target in self._unresolvable()
        )

    def _unresolvable(self) -> list[tuple[str, str, str]]:
        """Return ``(module, path:line, target)`` of imports climbing past the root.

        LayerScan keeps only the sites, not the importing module, and may not
        grow another accessor (its cohesion is at its cap), so the gauge asks
        the same edge extractor the scan used.
        """
        index = ModuleIndex(self._src)
        return PackageEdges(index, self._scan.config).unresolvable()

    def _unmatched(self) -> list[str]:
        used = set(self._scan.rings().values())
        return [n for n in self._scan.config.layer_names() if n not in used]

    def _empty(self) -> tuple[Gap, ...]:
        return tuple(
            Gap(
                self.CHECK,
                "unmatched-layer",
                name,
                "",
                0,
                f"layer {name!r} matches no module",
            )
            for name in self._unmatched()
        )
