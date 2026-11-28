"""The gauges of the goal command: each reads one check's gaps from a scan."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.gaps import Gap

if TYPE_CHECKING:
    from oo_ratchet.layers.scan import LayerScan


class LayersGauge:
    """The layers check as gaps: refused imports, IO imports, unplaced modules."""

    CHECK = "layers"

    _scan: LayerScan

    def __new__(cls, scan: LayerScan) -> Self:
        self = super().__new__(cls)
        self._scan = scan
        return self

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        return self.CHECK

    def gaps(self) -> tuple[Gap, ...]:
        """Return one gap per violating import edge and per unassigned module."""
        io = self._scan.io_edges
        edges = tuple(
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
        unplaced = tuple(
            Gap(self.CHECK, "unassigned-module", m, "", 0, f"no layer claims {m}")
            for m in self._scan.unassigned
        )
        return edges + unplaced
