"""The gauges of the goal command: each reads one check's gaps from a scan."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.stablepaths import StablePaths
from oo_ratchet.core.application.goalports import Gauge
from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.core.domain.standings import Standings
from oo_ratchet.design.scan import DesignScanner
from oo_ratchet.layers.package_edges import PackageEdges
from oo_ratchet.layers.scan import LayerScan

from .metricscan import ScannedSources
from .metricscan import UnscannableSourceError as UnscannableSourceError
from .suppressed import tally_of

if TYPE_CHECKING:
    from oo_ratchet.core.application.sourceports import SourceTree
    from oo_ratchet.core.domain.findings import Finding
    from oo_ratchet.core.domain.goalspec import GoalSpec, Target
    from oo_ratchet.core.domain.tallies import Tally
    from oo_ratchet.source_set import SourceSelection


class LayersGauge(Gauge):
    """The layers check as gaps: refused imports, IO imports, unplaced modules."""

    CHECK = "layers"

    _scan: LayerScan
    _src: SourceTree

    def __new__(cls, scan: LayerScan, src: SourceTree) -> Self:
        """Bind the layers scan and the source tree it was made from."""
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

    def layer_names(self) -> frozenset[str]:
        """Return the names of the declared layers."""
        return frozenset(self._scan.config.layer_names())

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


class DesignGauge(Gauge):
    """The design check as gaps: one per finding of a rule the target counts."""

    _check: str
    _rules: frozenset[str]
    _scanner: DesignScanner

    def __new__(cls, check: str, rules: frozenset[str], scanner: DesignScanner) -> Self:
        """Bind the check name, the rules it counts and the design scanner."""
        self = super().__new__(cls)
        self._check = check
        self._rules = rules
        self._scanner = scanner
        return self

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        return self._check

    def gaps(self) -> tuple[Gap, ...]:
        """Return a gap for each finding of a counted rule."""
        self._require_scannable()
        return tuple(self._gap(f) for f in self._counted())

    def _counted(self) -> tuple[Finding, ...]:
        return tuple(f for f in self._scanner.result.findings if f.rule in self._rules)

    def _require_scannable(self) -> None:
        skipped = self._scanner.result.skipped
        if skipped:
            names = ", ".join(sorted(str(p) for p in skipped))
            msg = f"cannot parse {names}: the design scan would be incomplete"
            raise UnscannableSourceError(msg)

    def _gap(self, f: Finding) -> Gap:
        """Return the gap of one finding: tier 0 for a ``Rules.TIER0`` rule, else 1."""
        tier = 0 if f.rule in Rules.TIER0 else 1
        module = self._scanner.module_key(Path(f.path))
        return Gap(self._check, f.rule, module, f.symbol, tier, f.detail)


class SuppressionsGauge(Gauge):
    """The suppressions check as gaps: one per suppression comment or ignore."""

    CHECK = "suppressions"
    TIER = 2

    _tally: Tally

    def __new__(cls, tally: Tally) -> Self:
        """Bind the suppression tally the gaps are read from."""
        self = super().__new__(cls)
        self._tally = tally
        return self

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        return self.CHECK

    def gaps(self) -> tuple[Gap, ...]:
        """Return one gap per counted suppression, repeated by its count."""
        return tuple(
            gap for path in sorted(self._tally.paths()) for gap in self._file(path)
        )

    def _file(self, path: str) -> list[Gap]:
        counts = self._tally.by_file[path]
        return [
            Gap(self.CHECK, category, path, "", self.TIER, f"{category} in {path}")
            for category, count in sorted(counts.items())
            for _ in range(count)
        ]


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
