"""The count of public names is a limit: it may rise to its target, never past it.

Comparing ``public_names`` value by value refused one more public function in
a module that exposed three, so each new function went into a module of its
own. It is ranked as a ceiling, like ``efferent_coupling``.
"""

from __future__ import annotations

from oo_ratchet.core.domain.metrics import Metric
from oo_ratchet.coupling.thresholds import COUPLING_METRICS

NAMES = COUPLING_METRICS.metric("public_names")


class TestPublicNamesLimit:
    def test_it_is_a_ceiling(self) -> None:
        assert "public_names" in COUPLING_METRICS.ceilings

    def test_a_rise_under_the_limit_is_not_a_regression(self) -> None:
        assert NAMES.better_or_equal(Metric.Change(current=4, baseline=3))

    def test_a_fall_under_the_limit_is_not_an_improvement(self) -> None:
        assert not NAMES.strictly_better(Metric.Change(current=3, baseline=4))

    def test_a_rise_across_the_limit_regresses(self) -> None:
        assert not NAMES.better_or_equal(Metric.Change(current=16, baseline=15))

    def test_over_the_limit_a_fall_improves_and_a_rise_regresses(self) -> None:
        assert NAMES.strictly_better(Metric.Change(current=17, baseline=18))
        assert not NAMES.better_or_equal(Metric.Change(current=19, baseline=18))
