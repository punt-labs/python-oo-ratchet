"""The gauge for each target of a goal, over one source selection."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.stablepaths import StablePaths
from oo_ratchet.core.domain.standings import Standings
from oo_ratchet.design.scan import DesignScanner
from oo_ratchet.layers.scan import LayerScan

from .gateinput import DesignGauge, LayersGauge, SuppressionsGauge
from .metricscan import ScannedSources
from .reviewedpaths import ReviewedPaths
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
        """Return where each declared target stands in the working tree.

        Raises:
            GoalConfigError: a reviewed record names no finding of the tree.
        """
        gauges = self.gauges()
        for _, gauge in gauges:
            if isinstance(gauge, DesignGauge):
                gauge.require_current()
        return Standings(tuple(g.measure(t) for t, g in gauges))

    def standings_in(self, checkout: Path) -> Standings:
        """Return the standings of a selection in the scratch ``checkout``.

        Gap identities are free of the checkout's path. A reviewed record
        that names no finding there is not an error: the checkout is another
        commit's tree.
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
        paths = ReviewedPaths(self._selection)
        return tuple((t, DesignGauge(check, t, scanner, paths)) for check, t in targets)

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
