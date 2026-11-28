"""The gauges of the goal command: each reads one check's gaps from a scan."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.ootree import OoTree
from oo_ratchet.core.application.policy import GatePolicy
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.coupling.config import CouplingConfig
from oo_ratchet.coupling.gateinput import GateInput
from oo_ratchet.coupling.trees import score_path
from oo_ratchet.layers.package_edges import PackageEdges
from oo_ratchet.oo.thresholds import OO_METRICS
from oo_ratchet.oo.tree import Scorer

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.sourceports import SourceTree
    from oo_ratchet.core.domain.metrics import Metric
    from oo_ratchet.core.domain.scores import Measurement
    from oo_ratchet.layers.scan import LayerScan
    from oo_ratchet.source_set import Source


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


class MetricGauge:
    """A check scored per file: one gap for each metric missing its target.

    A file that does not parse is one ``parse-error`` gap, so a broken file
    never reads as a clean one.
    """

    TIER = 2

    _check: str
    _measurement: Measurement
    _policy: GatePolicy

    def __new__(cls, check: str, measurement: Measurement, policy: GatePolicy) -> Self:
        self = super().__new__(cls)
        self._check = check
        self._measurement = measurement
        self._policy = policy
        return self

    @property
    def check(self) -> str:
        """Return the name of the check this gauge reads."""
        return self._check

    def gaps(self) -> tuple[Gap, ...]:
        """Return the unparseable files, then each (file, metric) over target."""
        errors = tuple(
            Gap(self._check, "parse-error", path, "", self.TIER, f"cannot parse {path}")
            for path in sorted(self._measurement.parse_errors)
        )
        return (*errors, *self._missed())

    def _missed(self) -> tuple[Gap, ...]:
        return tuple(
            Gap(self._check, m.name, score.path, "", self.TIER, self._detail(m, value))
            for score in self._measurement.scores
            for m in self._policy.for_path(score.path).metrics
            if (value := score.metrics.get(m.name)) is not None and not m.meets(value)
        )

    @staticmethod
    def _detail(metric: Metric, value: float) -> str:
        return f"{metric.name} is {value:g}; the target is {metric.describe()}"


class OoGauge(MetricGauge):
    """The oo check as gaps: each (file, metric) missing its absolute target."""

    CHECK = "oo"

    def __new__(cls, src: Source, root: Path) -> Self:
        names = OO_METRICS.names
        measured = OoTree(root, Scorer(src, root), names).measure()
        return super().__new__(cls, cls.CHECK, measured, GatePolicy(OO_METRICS.items))


class CouplingGauge(MetricGauge):
    """The coupling check as gaps, with the repository's per-file caps applied."""

    CHECK = "coupling"

    def __new__(cls, src: Source, root: Path) -> Self:
        config = CouplingConfig.load(root)
        gate_input = GateInput(config, score_path(src, root, config))
        return super().__new__(
            cls, cls.CHECK, gate_input.measurement, gate_input.policy
        )
