"""Update, Waive and RebaselineFiles, against in-memory ports."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from oo_ratchet.core.application.policy import GatePolicy
from oo_ratchet.core.application.reconcile import Reconcile
from oo_ratchet.core.application.update import Update
from oo_ratchet.core.application.waive import RebaselineFiles, Waive
from oo_ratchet.core.domain.changes import Diff
from oo_ratchet.core.domain.errors import IncompleteScanError
from oo_ratchet.core.domain.scores import Rows
from oo_ratchet.core.domain.verdicts import Failure, Verdict

from .doubles import BASE, MemoryStore, World, oo_policy

# All three are over max_complexity's limit of 10, where it is compared value
# by value; at or under the limit a move is neither a regression nor a gain.
OLD = {"max_complexity": 14.0}
BETTER = {"max_complexity": 12.0}
WORSE = {"max_complexity": 16.0}


def world(current: dict[str, float], stored: dict[str, float] = OLD) -> World:
    w = World()
    w.committed.baselines[BASE] = {"a.py": dict(OLD)}
    w.history.diff = Diff(frozenset({"a.py"}))
    w.source.scores = {"a.py": dict(current)}
    w.store.data = {"a.py": dict(stored)}
    return w


def update(w: World, *, require_base: bool = True) -> Verdict:
    return Update(*w.args(oo_policy())).run(
        base_ref=None, require_base=require_base, source="PL-1"
    )


def kinds(v: Verdict) -> list[str]:
    return [f.kind for f in v.failures]


def test_update_writes_an_improvement_and_audits_it() -> None:
    w = world(BETTER)
    v = update(w)
    assert v.passed
    assert v.improved == 1
    assert w.store.data == {"a.py": BETTER}
    rec = w.audit.log[-1]
    assert (rec.verdict, rec.files_improved, rec.source) == ("pass", 1, "PL-1")
    assert rec.deltas == {"a.py": {"max_complexity": [14.0, 12.0]}}
    assert rec.commit == "abc1234"


def test_update_refuses_a_regression_and_keeps_the_row() -> None:
    w = world(WORSE)
    v = update(w)
    assert kinds(v) == ["regression"]
    assert w.store.data == {"a.py": OLD}
    assert w.audit.log[-1].verdict == "fail"


def test_update_accepts_a_later_commit_giving_back_part_of_a_gain() -> None:
    # In-tree row holds an earlier gain (12); now 13: worse than in-tree, but
    # better than the merge base (14), so it is accepted.
    w = world({"max_complexity": 13.0}, stored=BETTER)
    assert update(w).passed
    assert w.store.data == {"a.py": {"max_complexity": 13.0}}


def test_update_backfills_missing_rows_without_inventing_gains() -> None:
    w = world(BETTER)
    w.source.scores["b.py"] = {"max_complexity": 3.0}
    v = update(w)
    assert v.written == ("b.py",)
    assert w.audit.log[-1].extra == {"backfilled": ["b.py"]}
    assert w.audit.log[-1].deltas == {"a.py": {"max_complexity": [14.0, 12.0]}}


def test_update_carries_a_rename_and_drops_the_source_row() -> None:
    w = World()
    w.committed.baselines[BASE] = {"old.py": dict(OLD)}
    w.history.diff = Diff(frozenset({"new.py"}), {"new.py": "old.py"})
    w.source.scores = {"new.py": dict(BETTER)}
    w.store.data = {"old.py": dict(OLD)}
    v = update(w)
    assert v.passed
    assert w.store.data == {"new.py": BETTER}
    assert v.removed == ("old.py",)


def test_update_refuses_a_regressed_rename_and_keeps_the_carried_row() -> None:
    w = World()
    w.committed.baselines[BASE] = {"old.py": dict(OLD)}
    w.history.diff = Diff(frozenset({"new.py"}), {"new.py": "old.py"})
    w.source.scores = {"new.py": dict(WORSE)}
    w.store.data = {"old.py": dict(OLD)}
    assert kinds(update(w)) == ["regression"]
    assert w.store.data == {"old.py": OLD}


def test_update_rewrites_a_reverted_file_whose_row_was_rewritten() -> None:
    w = world(OLD, stored=BETTER)
    w.history.diff = Diff()  # reverted: absent from the diff
    assert update(w).passed
    assert w.store.data == {"a.py": OLD}


def test_update_drops_the_row_of_a_vanished_file() -> None:
    w = world(BETTER)
    w.store.data["gone.py"] = dict(OLD)  # type: ignore[index]
    w.source.disk = {"a.py"}
    v = update(w)
    assert v.removed == ("gone.py",)
    assert w.store.data == {"a.py": BETTER}


def test_update_stops_on_a_parse_error_and_writes_nothing() -> None:
    w = world(BETTER)
    w.source.scores = {}
    w.source.broken = frozenset({"a.py"})
    with pytest.raises(IncompleteScanError, match=r"a\.py could not be parsed"):
        update(w)
    assert w.store.data == {"a.py": OLD}


def test_update_fails_closed_without_a_base() -> None:
    w = world(BETTER)
    w.history.refs = {}
    assert kinds(update(w)) == ["base-unresolvable"]
    assert kinds(update(w, require_base=False)) == ["base-stale"]
    w.store.data = None
    assert update(w, require_base=False).passed
    assert w.store.data == {"a.py": BETTER}


def test_relax_records_the_loosening_and_a_waiver() -> None:
    w = world(WORSE)
    v = Waive(*w.args(oo_policy())).relax("a.py", justify="why", source=None)
    assert v.passed
    assert w.store.data == {"a.py": WORSE}
    rec = w.audit.log[-1]
    assert rec.verdict == "relaxed"
    assert rec.reason == "why"
    assert rec.waivers()


def test_relax_refusals() -> None:
    relax = Waive(*world(WORSE).args(oo_policy()))
    assert kinds(relax.relax("a.py", justify=" ", source=None)) == [
        "blank-justification"
    ]
    assert kinds(relax.relax("zz.py", justify="x", source=None)) == ["not-scored"]
    w = world(BETTER)
    assert kinds(
        Waive(*w.args(oo_policy())).relax("a.py", justify="x", source=None)
    ) == ["nothing-to-relax"]
    w.store.data = {}
    assert kinds(
        Waive(*w.args(oo_policy())).relax("a.py", justify="x", source=None)
    ) == ["no-row"]


def test_rebaseline_files_blesses_a_within_cap_regression() -> None:
    # This table names no ceiling, so the metric is compared value by value:
    # 8 -> 9 is worse, and inside 15.
    policy = GatePolicy.from_table({"public_names": ("<=", 15)})
    w = world({"public_names": 9.0}, stored={"public_names": 8.0})
    v = RebaselineFiles(*w.args(policy)).run(["./a.py"], reason="r", source=None)
    assert v.passed
    assert w.store.data == {"a.py": {"public_names": 9.0}}
    assert w.audit.log[-1].waivers()


def test_rebaseline_files_records_no_waiver_for_a_move_inside_a_limit() -> None:
    # max_complexity is a ceiling: 8 -> 9 stays inside 10, so nothing is waived.
    w = world({"max_complexity": 9.0}, stored={"max_complexity": 8.0})
    v = RebaselineFiles(*w.args(oo_policy())).run(["./a.py"], reason="r", source=None)
    assert v.passed
    assert w.store.data == {"a.py": {"max_complexity": 9.0}}
    assert w.audit.log[-1].waivers() == frozenset()


def test_rebaseline_files_refuses_over_cap_and_regressed_per_file() -> None:
    w = world({"max_params": 7.0}, stored={"max_params": 6.0})
    w.source.scores["b.py"] = {"max_params": 1.0}
    w.store.data["b.py"] = {"max_params": 2.0}  # type: ignore[index]
    v = RebaselineFiles(*w.args(oo_policy())).run(
        ["a.py", "b.py", "nope.py"], reason="r", source=None
    )
    assert kinds(v) == ["refused"]
    assert len(v.failures[0].subjects) == 2
    assert v.written == ("b.py",)
    assert w.store.data["a.py"] == {"max_params": 6.0}  # type: ignore[index]
    assert w.store.data["b.py"] == {"max_params": 1.0}  # type: ignore[index]


def test_rebaseline_files_needs_a_reason() -> None:
    w = world(BETTER)
    v = RebaselineFiles(*w.args(oo_policy())).run(["a.py"], reason=" ", source=None)
    assert kinds(v) == ["blank-reason"]


def test_rebaseline_resets_everything_and_audits_removed_rows() -> None:
    w = world(WORSE)
    w.store.data["gone.py"] = dict(OLD)  # type: ignore[index]
    v = Waive(*w.args(oo_policy())).rebaseline(reason="r", source="s")
    assert v.passed
    assert w.store.data == {"a.py": WORSE}
    assert w.audit.log[-1].removed == ("gone.py",)
    assert w.audit.log[-1].verdict == "rebaseline"


def test_rebaseline_keeps_the_row_of_a_file_on_disk_outside_the_source() -> None:
    w = world(WORSE)
    w.store.data["other.py"] = dict(OLD)  # type: ignore[index]
    w.source.disk = {"a.py", "other.py"}
    v = Waive(*w.args(oo_policy())).rebaseline(reason="r", source=None)
    assert v.passed
    assert v.written == ("a.py",)
    assert v.kept == ("other.py",)
    assert w.store.data == {"a.py": WORSE, "other.py": OLD}
    assert w.audit.log[-1].removed == ()
    assert set(w.audit.log[-1].deltas) == {"a.py"}


def test_rebaseline_keeps_a_row_outside_the_source_whose_file_is_gone() -> None:
    """A file renamed in another package: that package's run carries its row."""
    w = world(WORSE)
    w.source.scores = {"pkg/a.py": WORSE}
    w.source.scope = "pkg/"
    w.store.data = {"pkg/a.py": dict(OLD), "pkg/gone.py": dict(OLD)}
    w.store.data["svc/renamed_away.py"] = dict(OLD)
    v = Waive(*w.args(oo_policy())).rebaseline(reason="r", source=None)
    assert v.kept == ("svc/renamed_away.py",)
    assert w.store.data == {"pkg/a.py": WORSE, "svc/renamed_away.py": OLD}
    assert w.audit.log[-1].removed == ("pkg/gone.py",)


@pytest.mark.parametrize("key", ["../other/x.py", "/abs/x.py"])
def test_rebaseline_drops_a_row_keyed_outside_the_repository(key: str) -> None:
    w = world(WORSE)
    w.source.scope = "pkg/"
    w.source.disk = {"a.py", key}
    w.store.data[key] = dict(OLD)  # type: ignore[index]
    v = Waive(*w.args(oo_policy())).rebaseline(reason="r", source=None)
    assert v.kept == ()
    assert w.store.data == {"a.py": WORSE}
    assert w.audit.log[-1].removed == (key,)


def test_rebaseline_refuses_a_blank_reason() -> None:
    w = world(WORSE)
    v = Waive(*w.args(oo_policy())).rebaseline(reason="  ", source=None)
    assert kinds(v) == ["blank-reason"]
    assert w.audit.log == []


class _RaisingAudit:
    """An audit sink whose write fails, as a full disk would."""

    def __init__(self) -> None:
        self.refused: list[object] = []

    def append(self, record: object) -> None:
        self.refused.append(record)
        raise OSError("disk full")

    def records(self) -> tuple[()]:
        return ()


def _failing(w: World) -> World:
    w.audit = _RaisingAudit()  # type: ignore[assignment]
    return w


def test_a_failed_audit_restores_the_rebaselined_rows() -> None:
    w = _failing(world(WORSE))
    with pytest.raises(OSError, match="disk full"):
        Waive(*w.args(oo_policy())).rebaseline(reason="r", source=None)
    assert w.store.data == {"a.py": OLD}


def test_a_failed_audit_removes_a_first_baseline() -> None:
    w = _failing(world(WORSE))
    w.store.data = None
    with pytest.raises(OSError, match="disk full"):
        Waive(*w.args(oo_policy())).rebaseline(reason="", source=None)
    assert not w.store.exists()


def test_a_failed_audit_restores_the_relaxed_row() -> None:
    w = _failing(world(WORSE))
    with pytest.raises(OSError, match="disk full"):
        Waive(*w.args(oo_policy())).relax("a.py", justify="why", source=None)
    assert w.store.data == {"a.py": OLD}


def test_a_first_rebaseline_needs_no_reason() -> None:
    w = world(WORSE)
    w.store.data = None
    v = Waive(*w.args(oo_policy())).rebaseline(reason="", source=None)
    assert v.passed
    assert w.audit.log[-1].reason is None


def test_a_later_rebaseline_without_a_reason_is_a_usage_error() -> None:
    w = world(WORSE)
    v = Waive(*w.args(oo_policy())).rebaseline(reason=" ", source=None)
    assert kinds(v) == ["blank-reason"]
    assert Failure.exit_code(v.failures) == 2


@dataclass
class _RaisingStore(MemoryStore):
    """A baseline whose writes fail from the ``fail_from``-th save on."""

    fail_from: int = 1
    saves: int = 0

    def save(self, rows: Rows) -> None:
        self.saves += 1
        if self.saves >= self.fail_from:
            raise OSError("no space left on device")
        super().save(rows)


def test_a_failed_audit_restores_the_updated_rows() -> None:
    w = _failing(world(BETTER))
    with pytest.raises(OSError, match="disk full"):
        update(w)
    assert w.store.data == {"a.py": OLD}


def test_a_failed_audit_restores_the_reconciled_rows() -> None:
    w = _failing(world(BETTER))
    w.history.refs = {None: BASE}
    with pytest.raises(OSError, match="disk full"):
        Reconcile(*w.args(oo_policy())).run(source=None)
    assert w.store.data == {"a.py": OLD}


def test_a_failed_bless_save_writes_no_audit_line() -> None:
    w = world(BETTER)
    store = _RaisingStore(data={"a.py": dict(OLD)})
    w.store = store
    with pytest.raises(OSError, match="no space"):
        RebaselineFiles(*w.args(oo_policy())).run(["a.py"], reason="r", source=None)
    assert w.audit.log == []


def test_a_failed_bless_audit_restores_the_rows() -> None:
    w = _failing(world(BETTER))
    with pytest.raises(OSError, match="disk full"):
        RebaselineFiles(*w.args(oo_policy())).run(["a.py"], reason="r", source=None)
    assert w.store.data == {"a.py": OLD}


def test_a_failed_restore_is_logged_and_the_audit_error_surfaces(
    caplog: pytest.LogCaptureFixture,
) -> None:
    w = _failing(world(WORSE))
    store = _RaisingStore(data={"a.py": dict(OLD)}, fail_from=2)
    w.store = store
    with pytest.raises(OSError, match="disk full") as caught:
        Waive(*w.args(oo_policy())).rebaseline(reason="r", source=None)
    assert isinstance(caught.value.__cause__, OSError)
    assert "no space" in str(caught.value.__cause__)
    assert any(
        r.levelname == "ERROR" and "without its audit entry" in r.getMessage()
        for r in caplog.records
    )
