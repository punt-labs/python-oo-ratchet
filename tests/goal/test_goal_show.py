"""``oo-ratchet goal show`` for the layers target: text, exit codes, bad input."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.goal.gateinput import LayersGauge
from oo_ratchet.layers.scan import LayerScan
from oo_ratchet.source_set import SourceSelection
from tests.layers_repo import PYPROJECT, LayersRepo

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

ADVISE = "[tool.oo-ratchet.goal.layers]\nallow = 0\n"
ENFORCE = '[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 0\n'
FIXED_KERNEL = "import app.kernel\n"
CLIMBING = "from ...elsewhere import thing\n"
GHOST = '\n[tool.oo-ratchet.layers.ghost]\nprefixes = ["ghost"]\nimports = []\n'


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


class TestEveryLayersProblemIsAGap:
    """``goal show`` may not say met while ``layers --check`` has problems."""

    def _write(self, repo: LayersRepo, allow: int) -> None:
        repo.edit("kernel", CLIMBING)
        repo.write("pyproject.toml", PYPROJECT + GHOST + _target(allow))

    def test_climbing_import_and_empty_layer_are_two_gaps(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        self._write(repo, 0)
        code, out, _ = goal.show()
        assert code == 1
        assert "2 gaps remain" in out

    @pytest.mark.usefixtures("goal")
    def test_each_climbing_import_is_its_own_gap_with_its_own_key(
        self, repo: LayersRepo
    ) -> None:
        repo.edit("kernel", CLIMBING + "from ...other import thing\n")
        repo.write("pyproject.toml", PYPROJECT + _target(0))
        src = repo.root / "src" / "app"
        selection = SourceSelection(src)
        gaps = LayersGauge(LayerScan(selection), selection).gaps()
        assert len(gaps) == 2
        assert len({g.key for g in gaps}) == 2
        assert all(":" not in g.symbol for g in gaps)

    def test_gap_count_equals_the_layers_problem_count(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        self._write(repo, 2)
        repo.edit("extra_a", "")
        repo.edit("extra_b", "")
        scan = LayerScan(SourceSelection(repo.root / "src" / "app"))
        assert len(scan.problems) == 4
        code, out, _ = goal.show()
        assert code == 1
        assert "2 gaps remain" in out
        assert "layers check has 4 (2 allowed)" in out
        assert "NOT MET" in out


def _target(allow: int) -> str:
    return f'\n[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = {allow}\n'


class TestArgumentParsing:
    def test_help_prints_usage_and_exits_0(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert dispatch(["goal", "show", "--help"]) == 0
        assert "Usage: oo-ratchet goal show" in capsys.readouterr().out

    def test_invalid_argument_is_a_usage_error(
        self, goal: GoalRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        goal.target(ADVISE)
        assert dispatch(["goal", "show", "--bogus-flag"]) == 2
        captured = capsys.readouterr()
        assert "No such option: --bogus-flag" in captured.err
        assert captured.out == ""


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

    def test_a_bad_llm_key_exits_2_naming_it(self, goal: GoalRunner) -> None:
        goal.target(ADVISE + "[tool.oo-ratchet.goal.llm]\nbase-url = 'https://x'\n")
        code, _, err = goal.show()
        assert code == 2
        assert "unknown key 'base-url'" in err

    def test_an_llm_table_is_accepted_beside_a_target(self, goal: GoalRunner) -> None:
        goal.target(ADVISE + "[tool.oo-ratchet.goal.llm]\nenabled = false\n")
        code, _, _ = goal.show()
        assert code == 0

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

    @pytest.mark.parametrize(
        ("argv", "says"),
        [
            (["goal"], "goal needs a command: show, summary, propose, guide"),
            (["goal", "frobnicate", "src"], "No such command 'frobnicate'"),
        ],
    )
    def test_missing_or_unknown_verb_exits_2(
        self, argv: list[str], says: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert dispatch(argv) == 2
        captured = capsys.readouterr()
        assert says in captured.err
        assert captured.out == ""


class _Records(logging.Handler):
    """Collect the goal command's own log records, which the dispatcher's root
    logging setup would otherwise hide from ``caplog``."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture
def records() -> Iterator[list[logging.LogRecord]]:
    logger = logging.getLogger("oo_ratchet")
    handler = _Records()
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    yield handler.records
    logger.removeHandler(handler)
    logger.setLevel(level)


class TestLogging:
    def test_unexpected_exception_logs_its_traceback_and_prints_one_error_line(
        self,
        goal: GoalRunner,
        monkeypatch: pytest.MonkeyPatch,
        records: list[logging.LogRecord],
    ) -> None:
        goal.target(ENFORCE)

        def boom(*_: object) -> None:
            raise RuntimeError("injected failure")

        monkeypatch.setattr(
            "oo_ratchet.core.application.goalcheck.GoalCheck.standing", boom
        )
        code, _, err = goal.show()
        assert code == 2
        says = "failed unexpectedly: RuntimeError: injected failure"
        assert f"oo-ratchet goal show: error: {says}" in err
        finished = [r for r in records if "Finished goal gate" in r.getMessage()]
        assert [(r.levelno, r.exc_info) for r in finished] == [(logging.ERROR, None)]
        traced = [r for r in records if r.exc_info is not None]
        assert [r.levelno for r in traced] == [logging.INFO]
        assert "Traceback" not in err

    def test_bad_input_logs_no_traceback(
        self, goal: GoalRunner, records: list[logging.LogRecord]
    ) -> None:
        goal.target("[tool.oo-ratchet.goal.layers]\nbogus = 1\n")
        code, _, err = goal.show()
        assert code == 2
        assert "bogus" in err
        assert all(r.exc_info is None for r in records)
        assert not [r for r in records if r.levelno >= logging.ERROR]


class TestUnexpectedException:
    def test_exception_exits_2_with_one_line_not_a_traceback(
        self, goal: GoalRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        goal.target(ENFORCE)

        def boom(*_: object) -> None:
            raise RuntimeError("injected failure")

        monkeypatch.setattr(
            "oo_ratchet.core.application.goalcheck.GoalCheck.standing", boom
        )
        code, out, err = goal.show()
        assert (code, out) == (2, "")
        assert "injected failure" in err
        assert "Traceback" not in err
