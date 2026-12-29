"""Check, run against in-memory ports."""

from __future__ import annotations

import pytest

from oo_ratchet.core.application.check import Check
from oo_ratchet.core.domain.changes import Diff
from oo_ratchet.core.domain.errors import IncompleteScanError
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.verdicts import Verdict

from .doubles import BASE, TIP, World, coupling_policy, oo_policy

WORSE = {"max_complexity": 12.0}
BETTER = {"max_complexity": 8.0}
BASE_ROW = {
    "encapsulation_ratio": 1.0,
    "max_params": 2.0,
    "max_complexity": 10.0,
    "complexity_excess": 4.0,
    "module_size": 100.0,
    "init_violations": 0.0,
    "public_attr_violations": 0.0,
    "future_annotations": 1.0,
}
OFF_TARGET = {**BASE_ROW, "max_complexity": 12.0}


def world(
    current: dict[str, float], base: dict[str, float] = BASE_ROW, *, intree: bool = True
) -> World:
    """One touched file ``a.py``: base row, in-tree row, current score."""
    w = World()
    w.committed.baselines[BASE] = {"a.py": dict(base)}
    w.history.diff = Diff(frozenset({"a.py"}))
    w.source.scores = {"a.py": dict(current)}
    w.store.data = {"a.py": dict(current if intree else base)}
    return w


def check(w: World, **kw: bool | str | None) -> Verdict:
    return Check(*w.args(oo_policy())).run(
        base_ref=kw.pop("base_ref", None),  # type: ignore[arg-type]
        require_base=bool(kw.pop("require_base", True)),
        **kw,  # type: ignore[arg-type]
    )


def kinds(v: Verdict) -> list[str]:
    return [f.kind for f in v.failures]


def test_regression_is_caught() -> None:
    v = check(world(WORSE))
    assert kinds(v) == ["regression", "no-improvement"]
    assert v.failures[0].subjects == ("a.py: max_complexity",)


def test_improvement_is_credited() -> None:
    # From over the limit of 10 (12) to inside it (8): an improvement.
    v = check(world(BETTER, OFF_TARGET))
    assert v.passed
    assert v.note == "at least one metric improved, no regressions"


def test_unchanged_off_target_file_fails_must_improve() -> None:
    assert kinds(check(world(OFF_TARGET, OFF_TARGET))) == ["no-improvement"]


def test_neutral_change_at_target_passes() -> None:
    v = check(world(BASE_ROW))
    assert v.passed
    assert v.note == "all touched files at target, no regressions"


def test_off_target_file_among_at_target_files_still_needs_improvement() -> None:
    w = world(OFF_TARGET, OFF_TARGET)
    w.committed.baselines[BASE] = {"a.py": dict(OFF_TARGET), "b.py": dict(BASE_ROW)}
    w.history.diff = Diff(frozenset({"a.py", "b.py"}))
    w.source.scores["b.py"] = dict(BASE_ROW)
    w.store.data = {"a.py": dict(OFF_TARGET), "b.py": dict(BASE_ROW)}
    assert kinds(check(w)) == ["no-improvement"]


def test_current_row_missing_a_metric_is_not_at_target() -> None:
    partial = {"max_complexity": 10.0}
    assert kinds(check(world(partial, BASE_ROW))) == ["no-improvement"]


def test_partially_scored_new_file_does_not_exempt_the_change() -> None:
    w = world(BASE_ROW)
    w.history.diff = Diff(frozenset({"a.py", "new.py"}))
    w.source.scores["new.py"] = {"max_complexity": 2.0}
    w.store.data = {"a.py": dict(BASE_ROW), "new.py": {"max_complexity": 2.0}}
    assert kinds(check(w)) == ["no-improvement"]


def test_fully_scored_new_file_beside_an_at_target_file_passes() -> None:
    w = world(BASE_ROW)
    w.history.diff = Diff(frozenset({"a.py", "new.py"}))
    w.source.scores["new.py"] = dict(BASE_ROW)
    w.store.data = {"a.py": dict(BASE_ROW), "new.py": dict(BASE_ROW)}
    assert check(w).passed


def _pure_add(row: dict[str, float]) -> World:
    w = World()
    w.committed.baselines[BASE] = {"other.py": dict(BASE_ROW)}
    w.history.diff = Diff(frozenset({"new.py"}))
    w.source.scores = {"new.py": dict(row)}
    w.store.data = {"new.py": dict(row)}
    return w


def test_pure_add_of_a_partially_scored_file_fails() -> None:
    assert kinds(check(_pure_add({"max_complexity": 2.0}))) == ["no-improvement"]


def test_pure_add_of_a_fully_scored_at_target_file_passes() -> None:
    assert check(_pure_add(BASE_ROW)).passed


def test_max_complexity_may_rise_to_its_limit_but_not_past_it() -> None:
    base = {**BASE_ROW, "max_complexity": 3.0}
    assert check(world({**BASE_ROW, "max_complexity": 10.0}, base)).passed
    past = check(world({**BASE_ROW, "max_complexity": 11.0}, base))
    assert kinds(past) == ["regression", "no-improvement"]


def test_allow_no_improvement_waives_only_that_gate() -> None:
    assert check(world(OFF_TARGET, OFF_TARGET), allow_no_improvement=True).passed
    assert kinds(check(world(WORSE), allow_no_improvement=True)) == ["regression"]


def test_in_tree_row_must_match_the_scores() -> None:
    v = check(world(BETTER, OFF_TARGET, intree=False))
    assert kinds(v) == ["stale-row"]


def test_audited_waiver_forgives_a_locked_regression() -> None:
    w = world(WORSE)
    w.audit.append(
        AuditRecord(verdict="relaxed", deltas={"a.py": {"max_complexity": [10, 12]}})
    )
    v = check(w)
    assert v.passed
    assert v.review is not None
    assert v.review.has_waiver


def test_waived_regression_without_improvement_does_not_claim_one() -> None:
    w = world(WORSE)
    w.audit.append(
        AuditRecord(verdict="relaxed", deltas={"a.py": {"max_complexity": [10, 12]}})
    )
    v = check(w)
    assert v.passed
    assert v.note == "no regressions (waived regression satisfies must-improve)"


def test_waiver_already_in_the_base_log_is_history() -> None:
    w = world(WORSE)
    record = AuditRecord(
        verdict="relaxed", deltas={"a.py": {"max_complexity": [10, 12]}}
    )
    w.audit.append(record)
    w.committed.audits[BASE] = (record,)
    assert kinds(check(w)) == ["regression", "no-improvement"]


def test_waiver_needs_the_in_tree_row_locked() -> None:
    w = world(WORSE, intree=False)
    w.audit.append(
        AuditRecord(verdict="relaxed", deltas={"a.py": {"max_complexity": [10, 12]}})
    )
    assert "regression" in kinds(check(w))


def test_reverted_file_with_rewritten_row_must_be_locked() -> None:
    w = world(BASE_ROW)
    w.history.diff = Diff()  # reverted: not in the diff
    w.store.data = {"a.py": BETTER}  # row still holds an earlier commit's gain
    assert kinds(check(w)) == ["stale-row"]


def test_untouched_change_passes() -> None:
    w = world(BASE_ROW)
    w.history.diff = Diff()
    assert check(w).passed


def test_rename_inherits_the_predecessor_row() -> None:
    w = World()
    w.committed.baselines[BASE] = {"old.py": dict(BASE_ROW)}
    w.history.diff = Diff(frozenset({"new.py"}), {"new.py": "old.py"})
    w.source.scores = {"new.py": dict(WORSE)}
    w.store.data = {"new.py": dict(WORSE)}
    assert kinds(check(w)) == ["regression", "no-improvement"]


def test_new_file_must_meet_targets() -> None:
    w = World()
    w.committed.baselines[BASE] = {"other.py": dict(BASE_ROW)}
    w.history.diff = Diff(frozenset({"new.py"}))
    w.source.scores = {"new.py": dict(WORSE)}
    w.store.data = {"new.py": dict(WORSE)}
    assert kinds(check(w)) == ["regression", "no-improvement"]


def test_parse_error_anywhere_stops_the_check() -> None:
    w = world(BETTER)
    w.source.broken = frozenset({"a.py"})
    with pytest.raises(IncompleteScanError, match=r"a\.py could not be parsed"):
        check(w)


def test_parse_error_stops_even_an_unresolved_first_adoption() -> None:
    w = world(BETTER)
    w.source.broken = frozenset({"elsewhere.py"})
    with pytest.raises(IncompleteScanError, match=r"elsewhere\.py could not be"):
        check(w, base_ref="missing")


def test_unresolvable_base_fails_under_require_base() -> None:
    w = world(BETTER)
    w.history.refs = {}
    assert kinds(check(w)) == ["base-unresolvable"]
    assert kinds(check(w, require_base=False)) == ["base-stale"]
    w.store.data = None
    assert check(w, require_base=False).passed


def test_base_without_baseline_bootstraps_only_at_adoption() -> None:
    w = world(BETTER)
    w.committed.baselines = {}
    w.history.refs = {None: BASE, "origin/main": TIP}
    assert check(w).passed
    w.committed.baselines[TIP] = {"a.py": dict(BASE_ROW)}
    assert kinds(check(w)) == ["base-predates-baseline"]
    assert check(w, tripwire=True).passed


def test_empty_base_baseline_fails_under_require_base() -> None:
    w = world(BETTER)
    w.committed.baselines[BASE] = {}
    assert kinds(check(w)) == ["base-empty"]


def test_regression_only_policy_holds_steady_and_flags_worse() -> None:
    w = world({"efferent_coupling": 9.0}, {"efferent_coupling": 9.0})
    run = Check(*w.args(coupling_policy())).run(base_ref=None, require_base=True)
    assert run.passed
    w.source.scores = {"a.py": {"efferent_coupling": 11.0}}
    run = Check(*w.args(coupling_policy())).run(base_ref=None, require_base=True)
    assert kinds(run) == ["regression"]


def test_regression_only_policy_reports_new_files_as_info() -> None:
    w = World()
    w.committed.baselines[BASE] = {}
    w.history.diff = Diff(frozenset({"new.py"}))
    w.source.scores = {"new.py": {"efferent_coupling": 99.0}}
    run = Check(*w.args(coupling_policy())).run(base_ref=None, require_base=False)
    assert run.passed
