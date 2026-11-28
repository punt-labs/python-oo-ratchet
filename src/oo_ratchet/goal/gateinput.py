"""The gauges of the goal command: each reads one check's gaps from a scan."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.design.scan import DesignScanner
from oo_ratchet.layers.package_edges import PackageEdges
from oo_ratchet.layers.scan import LayerScan

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalcheck import Gauge
    from oo_ratchet.core.application.sourceports import SourceTree
    from oo_ratchet.core.domain.goalspec import GoalSpec, Target
    from oo_ratchet.source_set import SourceSelection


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


class UnscannableSourceError(Exception):
    """A source file could not be parsed, so a scan would understate the gaps."""


class DesignGauge:
    """The design check as gaps: one per finding of a rule the target counts."""

    _check: str
    _rules: frozenset[str]
    _scanner: DesignScanner

    def __new__(cls, check: str, rules: frozenset[str], scanner: DesignScanner) -> Self:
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
        """Return a gap for each finding of a counted rule.

        Tier 0 is a rule in ``Rules.TIER0``, tier 1 any other.
        """
        result = self._scanner.result
        if result.skipped:
            names = ", ".join(sorted(str(p) for p in result.skipped))
            msg = f"cannot parse {names}: the design scan would be incomplete"
            raise UnscannableSourceError(msg)
        return tuple(
            Gap(
                self._check,
                f.rule,
                self._scanner.module_key(Path(f.path)),
                f.symbol,
                0 if f.rule in Rules.TIER0 else 1,
                f.detail,
            )
            for f in result.findings
            if f.rule in self._rules
        )


class GaugeSet:
    """The gauge for each target of a goal, over one source selection."""

    _spec: GoalSpec
    _selection: SourceSelection

    def __new__(cls, spec: GoalSpec, selection: SourceSelection) -> Self:
        self = super().__new__(cls)
        self._spec = spec
        self._selection = selection
        return self

    def gauges(self) -> tuple[tuple[Target, Gauge], ...]:
        """Return each declared target with the gauge that measures it."""
        spec, sel = self._spec, self._selection
        built: list[tuple[Target, Gauge]] = []
        if spec.layers is not None:
            built.append((spec.layers, LayersGauge(LayerScan(sel), sel)))
        scanner = DesignScanner(sel) if spec.design or spec.design_advisory else None
        if scanner is not None and spec.design is not None:
            built.append((spec.design, self._design("design", spec.design, scanner)))
        if scanner is not None and spec.design_advisory is not None:
            advisory = spec.design_advisory
            built.append((advisory, self._design("design-advisory", advisory, scanner)))
        return tuple(built)

    @staticmethod
    def _design(check: str, target: Target, scanner: DesignScanner) -> DesignGauge:
        return DesignGauge(check, target.rules, scanner)
