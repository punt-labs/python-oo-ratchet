"""The gauges of the per-file metric checks: ``oo`` and ``coupling``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.ootree import OoTree
from oo_ratchet.core.application.goalports import Gauge
from oo_ratchet.core.application.policy import GatePolicy
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.coupling.config import CouplingConfig, CouplingConfigError
from oo_ratchet.coupling.gateinput import GateInput
from oo_ratchet.coupling.trees import score_path
from oo_ratchet.oo.thresholds import OO_METRICS
from oo_ratchet.oo.tree import Scorer

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.domain.metrics import Metric
    from oo_ratchet.core.domain.scores import Measurement
    from oo_ratchet.source_set import Source


class UnscannableSourceError(Exception):
    """A source file could not be parsed, so a scan would understate the gaps."""


class MetricGauge(Gauge):
    """A check scored per file: one gap for each metric missing its target.

    A file that does not parse cannot be scored, so a count over the rest would
    understate the gaps: the gauge raises ``UnscannableSourceError`` instead.
    """

    TIER = 2

    _check: str
    _measurement: Measurement
    _policy: GatePolicy

    def __new__(cls, check: str, measurement: Measurement, policy: GatePolicy) -> Self:
        """Bind the check name, its measurement and the policy that scores it."""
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
        """Return each (file, metric) over target; raise on an unparseable file."""
        broken = self._measurement.parse_errors
        if broken:
            msg = (
                f"cannot parse {', '.join(sorted(broken))}: "
                f"the {self._check} scan would be incomplete"
            )
            raise UnscannableSourceError(msg)
        return self._missed()

    def _missed(self) -> tuple[Gap, ...]:
        return tuple(
            Gap(
                self._check,
                m.name,
                score.path,
                "",
                self.TIER,
                self._detail(m, value) + self._where(score.path, m.name),
                m.over(value),
            )
            for score in self._measurement.scores
            for m in self._policy.for_path(score.path).metrics
            if (value := score.metrics.get(m.name)) is not None and not m.meets(value)
        )

    @staticmethod
    def _detail(metric: Metric, value: float) -> str:
        return f"{metric.name} is {value:g}; the target is {metric.describe()}"

    def _where(self, path: str, metric: str) -> str:
        """Return what in ``path`` causes the miss of ``metric``, "" when unknown."""
        del path, metric
        return ""


class OoGauge(MetricGauge):
    """The oo check as gaps: each (file, metric) missing its absolute target."""

    CHECK = "oo"
    BRANCHES = "complexity_excess"
    """The metric whose gap names functions; one over `max_complexity` misses it too."""

    _scorer: Scorer

    def __new__(cls, src: Source, root: Path) -> Self:
        """Measure ``src`` under ``root`` against the absolute ``oo`` targets."""
        scorer = Scorer(src, root)
        measured = OoTree(root, scorer, OO_METRICS.names).measure()
        self = super().__new__(cls, cls.CHECK, measured, GatePolicy(OO_METRICS.items))
        self._scorer = scorer
        return self

    def _where(self, path: str, metric: str) -> str:
        """Return the functions of ``path`` with the most branches, "" otherwise."""
        return self._scorer.branches(path) if metric == self.BRANCHES else ""


class CouplingGauge(MetricGauge):
    """The coupling check as gaps, with the repository's per-file caps applied."""

    CHECK = "coupling"

    def __new__(cls, src: Source, root: Path) -> Self:
        """Measure ``src`` under ``root`` with the repository's coupling caps.

        Raises:
            GoalConfigError: When the coupling configuration cannot be loaded.
        """
        try:
            config = CouplingConfig.load(root)
        except CouplingConfigError as exc:
            raise GoalConfigError(str(exc)) from exc
        gate_input = GateInput(config, score_path(src, root, config))
        return super().__new__(
            cls, cls.CHECK, gate_input.measurement, gate_input.policy
        )
