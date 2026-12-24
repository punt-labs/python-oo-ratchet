"""``goal show`` sizes each problem, lists the largest first and says the fix."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.domain.metrics import Metric
from tests.layers_repo import LayersRepo

if TYPE_CHECKING:
    import pytest

GOAL = "\n[tool.oo-ratchet.goal.oo]\nallow = 0\n"
HEAD = "from __future__ import annotations\n\n\n"
BRANCHY = "def f{n}(x: int) -> int:\n" + "    if x == {n}:\n        x += 1\n" * 7
BIG = "src/app/zz_big.py"
SMALL = "src/app/aa_small.py"


def _module(functions: int) -> str:
    """Return a module of ``functions`` functions, each 3 branches over 5."""
    body = "\n\n".join(BRANCHY.format(n=n) + "    return x\n" for n in range(functions))
    return HEAD + body


def _report(repo: LayersRepo, out: pytest.CaptureFixture[str], *args: str) -> str:
    repo.write("pyproject.toml", GOAL)
    for module in ("__init__", "kernel", "service", "cli"):
        repo.edit(module, HEAD)
    repo.write(BIG, _module(6))
    repo.write(SMALL, _module(2))
    out.readouterr()
    dispatch(["goal", "show", str(repo.root / "src" / "app"), *args])
    captured = out.readouterr()
    assert not captured.err, captured.err
    return captured.out


class TestSizedGoal:
    def test_the_larger_problem_is_listed_first(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = _report(repo, capsys)
        assert BIG in out, out
        assert out.index(BIG) < out.index(SMALL)

    def test_each_fix_states_its_value_limit_and_size(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = " ".join(_report(repo, capsys).split())
        assert "complexity_excess is 18; the target is <= 5" in out
        assert "Size 2.6, priority 2.6." in out
        assert "Size 0.2, priority 0.2." in out

    def test_the_advice_names_the_move_and_not_a_command_to_run(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = " ".join(_report(repo, capsys).split())
        assert "fix what it reports" not in out
        assert "above 5" in out
        assert "` to see it." in out
        assert "Do not add small functions" in out

    def test_a_branch_problem_names_its_worst_functions(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = " ".join(_report(repo, capsys).split())
        assert "the most branches: `f0` (line 4) has 8, `f1` (line 22) has 8" in out

    def test_the_report_says_what_a_size_is(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = " ".join(_report(repo, capsys).split())
        assert "how far over its limit" in out

    def test_the_report_says_what_a_tier_is(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = " ".join(_report(repo, capsys).split())
        assert "tier 1 (weight 2), a design problem in a class" in out
        assert "Fixes are listed by priority, largest first" in out


class TestOver:
    def test_a_ceiling_is_sized_as_a_share_of_its_limit(self) -> None:
        assert Metric("complexity_excess", "<=", 5).over(18) == 2.6
        assert Metric("module_size", "<=", 400).over(800) == 1.0

    def test_a_floor_is_sized_by_the_shortfall(self) -> None:
        assert Metric("encapsulation_ratio", ">=", 1.0).over(0.25) == 0.75

    def test_a_count_with_a_zero_target_is_sized_by_the_count(self) -> None:
        assert Metric("init_violations", "==", 0).over(3) == 3.0

    def test_a_value_that_meets_its_target_has_no_size(self) -> None:
        assert Metric("avg_params", "<=", 4.0).over(2.0) == 0.0
