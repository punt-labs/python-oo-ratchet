"""The gauge that measures each declared check of the goal command."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.layers.scan import LayerScan

from .gateinput import LayersGauge
from .metricgauge import CouplingGauge, OoGauge

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.goalcheck import Gauge
    from oo_ratchet.source_set import Source, SourceSelection


class Gauges:
    """Build the gauge of a named check over one package."""

    _src: Source
    _selection: SourceSelection
    _root: Path

    def __new__(cls, src: Source, selection: SourceSelection, root: Path) -> Self:
        self = super().__new__(cls)
        self._src = src
        self._selection = selection
        self._root = root
        return self

    def of(self, check: str) -> Gauge:
        """Return the gauge for ``check``, or raise for a check with none."""
        if check == OoGauge.CHECK:
            return OoGauge(self._src, self._root)
        if check == CouplingGauge.CHECK:
            return CouplingGauge(self._src, self._root)
        if check == LayersGauge.CHECK:
            return LayersGauge(LayerScan(self._selection), self._selection)
        msg = f"no gauge reads the {check!r} check"
        raise GoalConfigError(msg)
