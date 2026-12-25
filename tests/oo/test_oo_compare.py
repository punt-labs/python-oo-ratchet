"""Unit tests for threshold semantics and per-file/whole-change review logic."""

from __future__ import annotations

from oo_ratchet.core.application.policy import GatePolicy
from oo_ratchet.core.domain.metrics import Metric
from oo_ratchet.core.domain.verdicts import FileReview, Review, Waiver
from oo_ratchet.oo.thresholds import OO_METRICS

POLICY = GatePolicy(OO_METRICS.items)
_NONE: frozenset[Waiver] = frozenset()
_WAIVE_W = frozenset({Waiver("sub/w.py", "max_complexity")})
_WAIVE_A = frozenset({Waiver("sub/a.py", "max_complexity")})


class TestThresholds:
    """Direction-aware comparison for <=, >=, and == metrics."""

    def test_le_metric_lower_is_better(self) -> None:
        # Over its limit of 10, max_complexity is compared value by value.
        assert OO_METRICS.metric("max_complexity").strictly_better(
            Metric.Change(11.0, 13.0)
        )
        assert not OO_METRICS.metric("max_complexity").strictly_better(
            Metric.Change(13.0, 11.0)
        )

    def test_ge_metric_higher_is_better(self) -> None:
        assert OO_METRICS.metric("encapsulation_ratio").strictly_better(
            Metric.Change(0.9, 0.8)
        )
        assert OO_METRICS.metric("encapsulation_ratio").better_or_equal(
            Metric.Change(0.8, 0.8)
        )

    def test_eq_metric_closer_to_target_is_better(self) -> None:
        # target is 1 for future_annotations; 1 is better than 0.
        assert OO_METRICS.metric("future_annotations").strictly_better(
            Metric.Change(1.0, 0.0)
        )
        assert not OO_METRICS.metric("future_annotations").strictly_better(
            Metric.Change(0.0, 1.0)
        )

    def test_meets_absolute_threshold(self) -> None:
        assert OO_METRICS.metric("module_size").meets(400.0)
        assert not OO_METRICS.metric("module_size").meets(401.0)

    def test_complexity_excess_under_target_is_a_ceiling(self) -> None:
        # A function growing from complexity 7 to 8 raises the excess (2 -> 3)
        # while it stays under the target of 5: not a regression, not an
        # improvement. Reaching the target itself (5) is the same.
        assert OO_METRICS.metric("complexity_excess").better_or_equal(
            Metric.Change(3, 2)
        )
        assert not OO_METRICS.metric("complexity_excess").strictly_better(
            Metric.Change(2, 3)
        )
        assert not OO_METRICS.metric("complexity_excess").strictly_better(
            Metric.Change(3, 2)
        )
        assert OO_METRICS.metric("complexity_excess").better_or_equal(
            Metric.Change(5, 0)
        )

    def test_complexity_excess_over_target_still_ratchets(self) -> None:
        assert not OO_METRICS.metric("complexity_excess").better_or_equal(
            Metric.Change(8, 7)
        )
        assert OO_METRICS.metric("complexity_excess").strictly_better(
            Metric.Change(6, 7)
        )
        assert not OO_METRICS.metric("complexity_excess").better_or_equal(
            Metric.Change(6, 4)
        )

    def test_avg_params_under_target_is_a_ceiling(self) -> None:
        assert OO_METRICS.metric("avg_params").better_or_equal(Metric.Change(3.5, 1.0))
        assert not OO_METRICS.metric("avg_params").strictly_better(
            Metric.Change(1.0, 3.5)
        )
        assert not OO_METRICS.metric("avg_params").better_or_equal(
            Metric.Change(4.5, 4.2)
        )

    def test_max_complexity_inside_its_limit_is_neither_worse_nor_better(self) -> None:
        # Moving a method onto the class that owns its data can take a file's
        # most complex function from 1 to 4. At or under 10 that is no defect.
        metric = OO_METRICS.metric("max_complexity")
        assert metric.better_or_equal(Metric.Change(4.0, 1.0))
        assert metric.better_or_equal(Metric.Change(10.0, 0.0))
        assert not metric.strictly_better(Metric.Change(1.0, 4.0))

    def test_max_complexity_over_its_limit_still_ratchets(self) -> None:
        metric = OO_METRICS.metric("max_complexity")
        assert not metric.better_or_equal(Metric.Change(11.0, 10.0))
        assert not metric.better_or_equal(Metric.Change(13.0, 12.0))
        assert metric.strictly_better(Metric.Change(11.0, 12.0))
        assert metric.strictly_better(Metric.Change(9.0, 12.0))

    def test_max_complexity_crossing_its_limit_is_judged_by_the_side_over_it(
        self,
    ) -> None:
        metric = OO_METRICS.metric("max_complexity")
        assert not metric.better_or_equal(Metric.Change(11.0, 9.0))
        assert metric.strictly_better(Metric.Change(3.0, 12.0))
        assert metric.strictly_better(Metric.Change(10.0, 11.0))


class TestFileReviewTracked:
    """A file present in the base baseline compares metric-by-metric.

    The values are over max_complexity's limit of 10, where it is compared
    value by value.
    """

    def test_improvement_is_detected(self) -> None:
        review = POLICY.review(
            "sub/w.py",
            {"max_complexity": 11.0},
            {"max_complexity": 13.0},
            {"max_complexity": 11.0},
            _NONE,
        )
        assert review.improved
        assert not review.regressed

    def test_regression_is_detected(self) -> None:
        review = POLICY.review(
            "sub/w.py",
            {"max_complexity": 13.0},
            {"max_complexity": 11.0},
            {"max_complexity": 13.0},
            _NONE,
        )
        assert review.regressed == ("max_complexity",)
        assert not review.improved

    def test_regression_waived_when_locked_and_relaxed(self) -> None:
        review = POLICY.review(
            "sub/w.py",
            {"max_complexity": 13.0},
            {"max_complexity": 11.0},
            {"max_complexity": 13.0},  # in-tree baseline locks the current value
            _WAIVE_W,  # relaxation belongs to the current change
        )
        assert review.waived == ("max_complexity",)
        assert not review.regressed

    def test_no_waiver_without_lock(self) -> None:
        review = POLICY.review(
            "sub/w.py",
            {"max_complexity": 14.0},
            {"max_complexity": 11.0},
            {"max_complexity": 13.0},  # in-tree baseline != current -> not locked
            _WAIVE_W,
        )
        assert review.regressed == ("max_complexity",)
        assert not review.waived

    def test_no_waiver_when_relaxation_not_in_current_change(self) -> None:
        # Locked to a worse value, but no relaxation scoped to this change.
        review = POLICY.review(
            "sub/w.py",
            {"max_complexity": 13.0},
            {"max_complexity": 11.0},
            {"max_complexity": 13.0},
            _NONE,
        )
        assert review.regressed == ("max_complexity",)
        assert not review.waived


class TestFileReviewNew:
    """A file absent from the base baseline is judged on absolute thresholds."""

    def test_new_file_passing_thresholds(self) -> None:
        review = POLICY.review(
            "sub/n.py", {**AT_TARGET, "max_complexity": 2.0}, None, None, _NONE
        )
        assert review.new_passes
        assert not review.regressed

    def test_new_file_failing_thresholds(self) -> None:
        review = POLICY.review("sub/n.py", {"max_complexity": 40.0}, None, None, _NONE)
        assert not review.new_passes
        assert review.regressed == ("max_complexity",)

    def test_each_scored_metric_is_graded_and_an_unscored_one_left_out(self) -> None:
        current = {"max_complexity": 40.0, "module_size": 400.0}
        review = POLICY.review("sub/n.py", current, None, None, _NONE)
        assert {(r.metric, r.current, r.status) for r in review.rows} == {
            ("max_complexity", "40.000", "FAIL"),
            ("module_size", "400.000", "PASS"),
        }
        assert not review.at_target

    def test_without_absolute_targets_a_new_file_is_only_informational(self) -> None:
        policy = GatePolicy(OO_METRICS.items, absolute_targets=False)
        review = policy.review("sub/n.py", {"max_complexity": 40.0}, None, None, _NONE)
        assert [r.status for r in review.rows] == ["INFO"]
        assert not review.regressed
        assert not review.new_passes
        assert not review.at_target
        whole = {**AT_TARGET, "max_complexity": 40.0}
        full = policy.review("sub/n.py", whole, None, None, _NONE)
        assert full.at_target
        assert not full.new_passes

    def test_a_complete_new_file_off_one_target_is_not_at_target(self) -> None:
        whole = {**AT_TARGET, "max_complexity": 40.0}
        review = POLICY.review("sub/n.py", whole, None, None, _NONE)
        assert not review.at_target
        assert not review.new_passes
        assert POLICY.review("sub/n.py", AT_TARGET, None, None, _NONE).at_target


class TestRefusals:
    """An update refuses a metric only when it is worse than every row compared."""

    def test_worse_than_every_row_is_refused_in_entry_order(self) -> None:
        entry = {"module_size": 600.0, "max_complexity": 14.0, "avg_params": 1.0}
        rows = [
            {"module_size": 500.0, "max_complexity": 12.0, "avg_params": 1.0},
            {"module_size": 550.0, "max_complexity": 13.0, "avg_params": 1.0},
        ]
        assert POLICY.refusals(entry, rows) == ["module_size", "max_complexity"]

    def test_no_worse_than_one_row_is_accepted(self) -> None:
        rows = [{"max_complexity": 12.0}, {"max_complexity": 14.0}]
        assert POLICY.refusals({"max_complexity": 14.0}, rows) == []

    def test_no_row_to_compare_refuses_nothing(self) -> None:
        assert POLICY.refusals({"max_complexity": 14.0}, []) == []


AT_TARGET = {
    "encapsulation_ratio": 1.0,
    "avg_params": 1.0,
    "max_complexity": 1.0,
    "complexity_excess": 0.0,
    "module_size": 50.0,
    "init_violations": 0.0,
    "public_attr_violations": 0.0,
    "future_annotations": 1.0,
}


def _tracked(path: str, *, improved: bool, value: float = 1.0) -> FileReview:
    base = {**AT_TARGET, "max_complexity": 13.0 if improved else value}
    current = {**AT_TARGET, "max_complexity": 1.0 if improved else value}
    return POLICY.review(path, current, base, current, _NONE)


class TestReviewGate:
    """The S5 improvement gate and its pure-add and waiver exemptions."""

    def test_existing_file_must_improve(self) -> None:
        stagnant = _tracked("sub/a.py", improved=False, value=12.0)
        new_ok = POLICY.review(
            "sub/b.py", {**AT_TARGET, "max_complexity": 2.0}, None, None, _NONE
        )
        review = Review((stagnant, new_ok))
        # An existing file is touched; a passing new file does not satisfy it.
        assert not review.improvement_satisfied

    def test_existing_file_at_target_satisfies(self) -> None:
        at_target = _tracked("sub/a.py", improved=False)
        assert Review((at_target,)).improvement_satisfied

    def test_off_target_file_among_at_target_files_does_not(self) -> None:
        files = (
            _tracked("sub/a.py", improved=False),
            _tracked("sub/b.py", improved=False, value=12.0),
        )
        assert not Review(files).improvement_satisfied

    def test_existing_file_improvement_satisfies(self) -> None:
        improved = _tracked("sub/a.py", improved=True)
        assert Review((improved,)).improvement_satisfied

    def test_pure_add_satisfied_by_new_file(self) -> None:
        new_ok = POLICY.review(
            "sub/b.py", {**AT_TARGET, "max_complexity": 2.0}, None, None, _NONE
        )
        assert Review((new_ok,)).improvement_satisfied

    def test_waiver_exempts_gate(self) -> None:
        waived = POLICY.review(
            "sub/a.py",
            {"max_complexity": 13.0},
            {"max_complexity": 11.0},
            {"max_complexity": 13.0},
            _WAIVE_A,
        )
        review = Review((waived,))
        assert review.has_waiver
        assert review.improvement_satisfied
        assert not review.has_regression
