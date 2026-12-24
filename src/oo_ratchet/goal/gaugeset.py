"""The gauge for each target of a goal, over one source selection."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.stablepaths import StablePaths
from oo_ratchet.core.domain.standings import Standings
from oo_ratchet.design.scan import DesignScanner
from oo_ratchet.layers.scan import LayerScan

from .gateinput import DesignGauge, LayersGauge, SuppressionsGauge
from .metricscan import ScannedSources
from .suppressed import tally_of

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.goalports import Gauge
    from oo_ratchet.core.domain.goalspec import GoalSpec, Target
    from oo_ratchet.source_set import SourceSelection


class GaugeSet:
    """The gauge for each target of a goal, over one source selection."""

    _spec: GoalSpec
    _selection: SourceSelection

    def __new__(cls, spec: GoalSpec, selection: SourceSelection) -> Self:
        """Bind the goal declaration and the source selection to measure."""
        self = super().__new__(cls)
        self._spec = spec
        self._selection = selection
        return self

    def gauges(self) -> tuple[tuple[Target, Gauge], ...]:
        """Return each declared target with the gauge that measures it."""
        return (
            *self._layers(),
            *self._design(),
            *self._metrics(),
            *self._suppressions(),
        )

    def standings(self) -> Standings:
        """Return where each declared target stands."""
        return Standings(tuple(g.measure(t) for t, g in self.gauges()))

    def standings_in(self, checkout: Path) -> Standings:
        """Return the standings of a selection in the scratch ``checkout``.

        Gap identities are free of the checkout's path.
        """
        stable = ((t, StablePaths.of(g, checkout)) for t, g in self.gauges())
        return Standings(tuple(g.measure(t) for t, g in stable))

    def _layers(self) -> tuple[tuple[Target, Gauge], ...]:
        target = self._spec.layers
        if target is None:
            return ()
        sel = self._selection
        return ((target, LayersGauge(LayerScan(sel), sel)),)

    def _design(self) -> tuple[tuple[Target, Gauge], ...]:
        targets = self._spec.design_targets()
        if not targets:
            return ()
        scanner = DesignScanner(self._selection)
        return tuple((t, DesignGauge(check, t.rules, scanner)) for check, t in targets)

    def _metrics(self) -> tuple[tuple[Target, Gauge], ...]:
        spec = self._spec
        return ScannedSources(self._selection).metric_gauges(spec.oo, spec.coupling)

    def _suppressions(self) -> tuple[tuple[Target, Gauge], ...]:
        target = self._spec.suppressions
        if target is None:
            return ()
        sources = ScannedSources(self._selection)
        sources.require_complete()
        sources.require_tokenizable()
        tally = tally_of(self._selection, target, sources.root())
        return ((target, SuppressionsGauge(tally)),)
