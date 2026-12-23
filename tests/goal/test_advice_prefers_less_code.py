"""The fixed advice and the improve guide name the fix that leaves less code first."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.domain.causes import Cause
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.remedies import Remedies
from tests.goal.test_goal_show import ENFORCE, GoalRunner

if TYPE_CHECKING:
    import pytest

    from tests.layers_repo import LayersRepo


def _advice(check: str, rule: str) -> str:
    gap = Gap(check, rule, "app/a.py", "", 1, "")
    return Remedies().advice(Cause(f"{check}:{rule}:app/a.py", (gap,)))


def _guide(capsys: pytest.CaptureFixture[str]) -> str:
    capsys.readouterr()
    assert dispatch(["goal", "guide"]) == 0
    return " ".join(capsys.readouterr().out.split())


def test_goal_show_offers_a_protocol_for_a_layer_edge_last(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    goal = GoalRunner(repo, capsys)
    goal.target(ENFORCE)
    _, out, _ = goal.show("--json")
    advice = str(json.loads(out)["next"][0]["advice"])
    assert advice.startswith("Pass in what the importer needs, or move")
    assert advice.index("Only when") < advice.index("Protocol")


def test_an_io_edge_is_fixed_by_passing_the_result_in_first() -> None:
    advice = _advice("layers", "io-edge")
    assert advice.startswith("Do the IO in an adapter and pass the result in.")
    assert advice.index("Only when") < advice.index("port")


def test_a_module_over_the_size_cap_deletes_before_it_splits() -> None:
    advice = _advice("design", "size-cap")
    assert advice.index("Delete what nothing uses") < advice.index("split")


def test_a_thick_entry_is_not_told_to_add_a_class() -> None:
    advice = _advice("design", "thick-entry")
    assert "into a class" not in advice
    assert "an existing class or a module function" in advice


def test_the_guide_prefers_deleting_inlining_and_merging(
    capsys: pytest.CaptureFixture[str],
) -> None:
    guide = _guide(capsys)
    assert "delete, inline or merge before you add a class" in guide


def test_the_guide_forbids_clearing_a_gap_with_a_hollow_class(
    capsys: pytest.CaptureFixture[str],
) -> None:
    guide = _guide(capsys)
    assert "a class with no state of its own" in guide
    assert "only carries another class's fields" in guide
    assert "or write a module function" in guide
