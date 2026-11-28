"""``oo-ratchet goal show`` for the layers target: text, exit codes, bad input."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

import pytest

from oo_ratchet.__main__ import main as dispatch
from tests.layers_repo import PYPROJECT, LayersRepo

if TYPE_CHECKING:
    from pathlib import Path

ADVISE = "[tool.oo-ratchet.goal.layers]\nallow = 0\n"
ENFORCE = '[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 0\n'
FIXED_KERNEL = "import app.kernel\n"


class GoalRunner:
    """Run ``goal show`` through the real dispatcher and capture both streams."""

    _repo: LayersRepo
    _out: pytest.CaptureFixture[str]

    def __new__(cls, repo: LayersRepo, out: pytest.CaptureFixture[str]) -> Self:
        self = super().__new__(cls)
        self._repo = repo
        self._out = out
        return self

    def target(self, goal_toml: str) -> None:
        """Write the repository's pyproject with ``goal_toml`` appended."""
        self._repo.write("pyproject.toml", PYPROJECT + "\n" + goal_toml)

    def show(self, *args: str, src: Path | None = None) -> tuple[int, str, str]:
        """Return the exit code, stdout and stderr of ``goal show``."""
        self._out.readouterr()
        where = src or self._repo.root / "src" / "app"
        code = dispatch(["goal", "show", str(where), *args])
        captured = self._out.readouterr()
        return code, captured.out, captured.err


@pytest.fixture
def goal(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> GoalRunner:
    """Return a runner over the sandbox repo, whose kernel breaks the layers."""
    return GoalRunner(repo, capsys)


class TestMet:
    def test_clean_package_exits_0_and_says_met(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.edit("kernel", FIXED_KERNEL)
        goal.target(ENFORCE)
        code, out, err = goal.show()
        assert code == 0
        assert "met" in out
        assert "NOT MET" not in out
        assert err == ""


class TestUnmet:
    def test_advise_prints_the_distance_and_exits_0(self, goal: GoalRunner) -> None:
        goal.target(ADVISE)
        code, out, _ = goal.show()
        assert code == 0
        assert "NOT MET" in out
        assert "1 gap remains" in out
        assert "tier 0: 1" in out
        assert "layers check has 1" in out

    def test_enforce_exits_1(self, goal: GoalRunner) -> None:
        goal.target(ENFORCE)
        code, out, _ = goal.show()
        assert code == 1
        assert "NOT MET" in out
        assert "enforced" in out

    def test_allowance_makes_the_target_met(self, goal: GoalRunner) -> None:
        goal.target('[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 1\n')
        code, out, _ = goal.show()
        assert code == 0
        assert "NOT MET" not in out

    def test_goal_level_mode_applies_to_the_layers_target(
        self, goal: GoalRunner
    ) -> None:
        goal.target('[tool.oo-ratchet.goal]\nmode = "enforce"\n' + ADVISE)
        assert goal.show()[0] == 1


class TestBadInput:
    def test_unknown_key_exits_2_naming_the_key(self, goal: GoalRunner) -> None:
        goal.target("[tool.oo-ratchet.goal.layers]\nbogus = 1\n")
        code, out, err = goal.show()
        assert (code, out) == (2, "")
        assert "bogus" in err

    def test_negative_allow_exits_2(self, goal: GoalRunner) -> None:
        goal.target("[tool.oo-ratchet.goal.layers]\nallow = -1\n")
        code, _, err = goal.show()
        assert code == 2
        assert "allow" in err

    def test_bad_mode_exits_2(self, goal: GoalRunner) -> None:
        goal.target('[tool.oo-ratchet.goal.layers]\nmode = "loud"\n')
        code, _, err = goal.show()
        assert code == 2
        assert "loud" in err

    def test_no_goal_table_exits_2(self, goal: GoalRunner) -> None:
        code, _, err = goal.show()
        assert code == 2
        assert "[tool.oo-ratchet.goal]" in err

    def test_unsupported_check_exits_2_not_silently_ignored(
        self, goal: GoalRunner
    ) -> None:
        goal.target(ADVISE + "[tool.oo-ratchet.goal.oo]\nallow = 0\n")
        code, _, err = goal.show()
        assert code == 2
        assert "not yet supported" in err
        assert "oo" in err

    def test_unknown_check_table_exits_2(self, goal: GoalRunner) -> None:
        goal.target(ADVISE + "[tool.oo-ratchet.goal.speling]\nallow = 0\n")
        code, _, err = goal.show()
        assert code == 2
        assert "speling" in err

    def test_source_that_is_not_a_package_exits_2(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        goal.target(ADVISE)
        code, _, err = goal.show(src=repo.root / "src" / "missing")
        assert code == 2
        assert "missing" in err

    def test_missing_layers_table_exits_2(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.write("pyproject.toml", ADVISE)
        code, _, err = goal.show()
        assert code == 2
        assert "oo-ratchet.layers" in err

    @pytest.mark.parametrize("argv", [["goal"], ["goal", "frobnicate", "src"]])
    def test_missing_or_unknown_verb_exits_2(
        self, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert dispatch(argv) == 2
        assert "goal show" in capsys.readouterr().err


class TestUnexpectedException:
    def test_exception_exits_2_with_one_line_not_a_traceback(
        self, goal: GoalRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        goal.target(ENFORCE)

        def boom(*_: object) -> None:
            raise RuntimeError("injected failure")

        monkeypatch.setattr("oo_ratchet.goal.cli.GoalCheck.standing", boom)
        code, out, err = goal.show()
        assert (code, out) == (2, "")
        assert "injected failure" in err
        assert "Traceback" not in err
