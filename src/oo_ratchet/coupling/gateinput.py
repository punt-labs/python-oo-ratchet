"""What the shared gate core needs from a coupling scan: a policy and scores."""

from __future__ import annotations

from dataclasses import replace
from typing import Self

from oo_ratchet.core.application.pathtargets import PathTargets
from oo_ratchet.core.application.policy import GatePolicy
from oo_ratchet.core.domain.metrics import Metric
from oo_ratchet.core.domain.scores import Measurement, Score

from .config import CouplingConfig
from .scorer import CouplingScorer
from .thresholds import COUPLING_METRICS, MAIN_METRICS, CouplingTargets


class GateInput:
    """Translate a scored tree and its settings into the core's own types."""

    _config: CouplingConfig
    _scorer: CouplingScorer
    _committed: CouplingConfig

    def __new__(
        cls,
        config: CouplingConfig,
        scorer: CouplingScorer,
        committed: CouplingConfig | None = None,
    ) -> Self:
        """Hold the config, the scorer and the committed base config.

        ``committed`` defaults to an empty config.
        """
        self = super().__new__(cls)
        self._config = config
        self._scorer = scorer
        self._committed = committed or CouplingConfig()
        return self

    @property
    def measurement(self) -> Measurement:
        """Return the scored files and the unparseable ones."""
        names = COUPLING_METRICS.names
        scores = tuple(
            Score(str(r["file"]), {k: float(r[k]) for k in names if k in r})
            for r in self._scorer.results
            if "error" not in r
        )
        return Measurement(scores, self._scorer.parse_errors)

    def _rankable(self, metrics: tuple[Metric, ...]) -> tuple[Metric, ...]:
        """Return ``metrics``, none a ceiling when the base's caps are unknown."""
        if not self._committed.unreadable:
            return metrics
        return tuple(replace(m, ceiling=False) for m in metrics)

    @property
    def policy(self) -> GatePolicy:
        """Return the coupling gate's policy.

        Regression-only, judged against the in-tree rows. ``__main__.py``,
        each capped path and each file of a kind are judged by their own targets.
        """
        capped = CouplingTargets(
            self._config.caps, self._committed.caps, self._scorer.kinds
        ).capped()
        return GatePolicy(
            self._rankable(COUPLING_METRICS.items),
            must_improve=False,
            absolute_targets=False,
            lock_rows=False,
            in_tree_only=True,
            detailed_refusals=True,
            targets=PathTargets(
                (("__main__.py", self._rankable(MAIN_METRICS.items)),),
                {path: self._rankable(found) for path, found in capped.items()},
            ),
            names_neutral=True,
        )
