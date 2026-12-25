"""The stores and the targets answer what their callers used to reach in for."""

from __future__ import annotations

from pathlib import Path

from oo_ratchet.core.adapters.edgefiles import JsonEdgeStore
from oo_ratchet.core.adapters.tallyfiles import JsonLedger
from oo_ratchet.core.domain.edges import EdgeBook
from oo_ratchet.core.domain.layer_edges import Edge
from oo_ratchet.coupling.thresholds import CouplingTargets

OURS = Edge("app.kernel", "app.service")
THEIRS = Edge("other.a", "other.b")


def test_the_edge_store_returns_one_package_of_its_rows(tmp_path: Path) -> None:
    store = JsonEdgeStore(tmp_path / "layers.json")
    store.save(EdgeBook(frozenset({OURS, THEIRS})))
    reopened = JsonEdgeStore(tmp_path / "layers.json")
    assert reopened.scoped("app") == {OURS}
    assert reopened.scoped("absent") == frozenset()


def test_an_absent_edge_store_has_no_rows_for_a_package(tmp_path: Path) -> None:
    assert JsonEdgeStore(tmp_path / "layers.json").scoped("app") == frozenset()


def test_the_ledger_store_drops_what_the_base_already_carries(tmp_path: Path) -> None:
    store = JsonLedger(tmp_path / "relax.json")
    store.save(store.with_ceiling("a.py", 2, "old"))
    base = store.ledger()
    store.save(store.with_ceiling("b.py", 3, "new"))
    assert set(store.surviving(base).entries) == {"b.py"}
    assert set(store.surviving(None).entries) == {"a.py", "b.py"}


def test_targets_judge_each_score_by_its_own_path() -> None:
    targets = CouplingTargets({"big.py": {"efferent_coupling": 20}})
    scores = [("big.py", 18.0), ("small.py", 10.0)]
    assert targets.all_meet("efferent_coupling", scores)
    assert not targets.all_meet("efferent_coupling", [*scores, ("small.py", 11.0)])
    assert not targets.all_meet("efferent_coupling", [("big.py", 21.0)])
    assert targets.all_meet("efferent_coupling", [])
