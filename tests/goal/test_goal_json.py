"""``oo-ratchet goal show --json``: one sorted JSON object, and one for errors."""

from __future__ import annotations

import json

import pytest

from oo_ratchet.__main__ import main as dispatch
from tests.goal.test_goal_show import (
    ADVISE,
    CLIMBING,
    ENFORCE,
    FIXED_KERNEL,
    GHOST,
    GoalRunner,
    _target,
)
from tests.layers_repo import PYPROJECT, LayersRepo

ADVICE = (
    "Move what the importers use behind a Protocol in the application ring "
    "and implement it in an adapter."
)
UNMET_GOLDEN = (
    '{"causes": [{"check": "layers", "gaps": [{"module": "app.kernel", '
    '"rule": "layer-edge", "symbol": "app.service"}], '
    '"id": "layers:edge:kernel:app.service", "tier": 0}], '
    '"distance": {"tiers": {"0": 1, "1": 0, "2": 0}, "total": 1}, '
    '"met": false, "next": [{"advice": "' + ADVICE + '", "check": "layers", '
    '"clears": 1, "id": "layers:edge:kernel:app.service", "modules": 1, '
    '"tier": 0, "why": "app.kernel (kernel) imports app.service, '
    'which kernel may not."}], '
    '"target_changed": false, "targets": [{"allow": 0, "check": "layers", "count": 1, '
    '"excess": 1, "met": false, "mode": "enforce"}], "trade_cap": 5, "version": 1}\n'
)


@pytest.fixture
def goal(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> GoalRunner:
    """Return a runner over the sandbox repo, whose kernel breaks the layers."""
    return GoalRunner(repo, capsys)


def _error_of(out: str) -> str:
    body = json.loads(out)
    assert list(body) == ["error"]
    return str(body["error"])


def test_goal_show_json_golden(goal: GoalRunner) -> None:
    goal.target(ENFORCE)
    code, out, err = goal.show("--json")
    assert code == 1
    assert out == UNMET_GOLDEN
    assert err == ""


def test_json_is_byte_identical_across_runs(goal: GoalRunner) -> None:
    goal.target(ENFORCE)
    assert goal.show("--json")[1] == goal.show("--json")[1]


def test_met_target_reports_met_true_and_exits_0(
    goal: GoalRunner, repo: LayersRepo
) -> None:
    repo.edit("kernel", FIXED_KERNEL)
    goal.target(ENFORCE)
    code, out, _ = goal.show("--json")
    body = json.loads(out)
    assert code == 0
    assert body["met"] is True
    assert body["distance"]["total"] == 0
    assert body["targets"][0]["excess"] == 0


def test_advise_target_exits_0_but_reports_unmet(goal: GoalRunner) -> None:
    goal.target(ADVISE)
    code, out, _ = goal.show("--json")
    body = json.loads(out)
    assert code == 0
    assert body["met"] is False
    assert body["targets"][0]["mode"] == "advise"


def test_text_output_is_unchanged_without_the_flag(goal: GoalRunner) -> None:
    goal.target(ENFORCE)
    _, out, _ = goal.show()
    assert not out.startswith("{")
    assert "NOT MET" in out


class TestErrorsAreOneJsonObject:
    def test_config_error_prints_error_object_on_stdout_and_exits_2(
        self, goal: GoalRunner
    ) -> None:
        goal.target("[tool.oo-ratchet.goal.layers]\nbogus = 1\n")
        code, out, err = goal.show("--json")
        assert code == 2
        assert "bogus" in _error_of(out)
        assert "bogus" in err

    def test_missing_source_prints_error_object(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        goal.target(ENFORCE)
        code, out, err = goal.show("--json", src=repo.root / "nowhere")
        assert code == 2
        assert "Not found" in _error_of(out)
        assert "Not found" in err

    def test_no_goal_table_prints_error_object(self, goal: GoalRunner) -> None:
        code, out, err = goal.show("--json")
        assert code == 2
        assert "[tool.oo-ratchet.goal]" in _error_of(out)
        assert "[tool.oo-ratchet.goal]" in err


class TestArgumentErrorsAreOneJsonObject:
    def test_unknown_flag_under_json_prints_error_object(
        self, goal: GoalRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        goal.target(ENFORCE)
        capsys.readouterr()
        with pytest.raises(SystemExit) as stop:
            dispatch(["goal", "show", "--json", "--bogus"])
        assert stop.value.code == 2
        captured = capsys.readouterr()
        assert _error_of(captured.out)
        assert "unrecognized arguments" in captured.err

    def test_two_roots_without_namespace_prints_error_object(
        self,
        goal: GoalRunner,
        repo: LayersRepo,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        goal.target(ENFORCE)
        capsys.readouterr()
        src = str(repo.root / "src" / "app")
        with pytest.raises(SystemExit) as stop:
            dispatch(["goal", "show", src, src, "--json"])
        assert stop.value.code == 2
        assert _error_of(capsys.readouterr().out)

    def test_abbreviated_json_flag_is_honored_for_errors(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        goal.target(ENFORCE)
        code, out, _ = goal.show("--js", src=repo.root / "nowhere")
        assert code == 2
        assert "Not found" in _error_of(out)

    def test_abbreviated_json_flag_prints_the_json_report(
        self, goal: GoalRunner
    ) -> None:
        goal.target(ENFORCE)
        assert goal.show("--js")[1] == UNMET_GOLDEN

    @pytest.mark.usefixtures("goal")
    def test_help_under_json_exits_0_with_no_error_object(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        capsys.readouterr()
        with pytest.raises(SystemExit) as stop:
            dispatch(["goal", "show", "--json", "--help"])
        assert stop.value.code == 0
        assert '"error"' not in capsys.readouterr().out


class TestUnexpectedExceptionUnderJson:
    def test_prints_error_object_and_the_error_line(
        self, goal: GoalRunner, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        goal.target(ENFORCE)

        def boom(*_: object) -> None:
            raise RuntimeError("injected failure")

        monkeypatch.setattr(
            "oo_ratchet.core.application.goalcheck.GoalCheck.standing", boom
        )
        code, out, err = goal.show("--json")
        assert code == 2
        assert json.loads(out) == {"error": "injected failure"}
        assert "ERROR" in err
        assert "injected failure" in err


class TestCountIsNotExcess:
    """``count`` is every gap; ``excess`` is only what is over the allowance."""

    def _four_gaps(self, repo: LayersRepo, allow: int) -> None:
        repo.edit("kernel", CLIMBING)
        repo.write("pyproject.toml", PYPROJECT + GHOST + _target(allow))
        repo.edit("extra_a", "")
        repo.edit("extra_b", "")

    def test_allow_below_count_reports_count_4_excess_2_unmet(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        self._four_gaps(repo, 2)
        code, out, _ = goal.show("--json")
        target = json.loads(out)["targets"][0]
        assert code == 1
        assert (target["count"], target["excess"], target["allow"]) == (4, 2, 2)
        assert target["met"] is False
        assert json.loads(out)["met"] is False

    def test_allow_covering_count_reports_met_with_zero_excess(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        self._four_gaps(repo, 4)
        code, out, _ = goal.show("--json")
        target = json.loads(out)["targets"][0]
        assert code == 0
        assert (target["count"], target["excess"]) == (4, 0)
        assert target["met"] is True


class TestNamespaceAndVerbErrors:
    def test_namespace_without_a_value_prints_error_object(
        self, goal: GoalRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        goal.target(ENFORCE)
        capsys.readouterr()
        with pytest.raises(SystemExit) as stop:
            dispatch(["goal", "show", "--json", "--namespace"])
        assert stop.value.code == 2
        assert _error_of(capsys.readouterr().out)

    def test_namespace_matching_nothing_prints_error_object(
        self, goal: GoalRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        goal.target(ENFORCE)
        capsys.readouterr()
        with pytest.raises(SystemExit) as stop:
            dispatch(["goal", "show", "--json", "--namespace", "nosuchns"])
        assert stop.value.code == 2
        assert _error_of(capsys.readouterr().out)

    def test_unknown_verb_under_json_prints_error_object(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        capsys.readouterr()
        assert dispatch(["goal", "bogus", "--json"]) == 2
        captured = capsys.readouterr()
        assert "expected a verb" in _error_of(captured.out)
        assert "expected a verb" in captured.err

    def test_missing_verb_under_json_prints_error_object(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        capsys.readouterr()
        assert dispatch(["goal", "--json"]) == 2
        assert "expected a verb" in _error_of(capsys.readouterr().out)

    def test_unknown_verb_without_json_prints_no_stdout(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        capsys.readouterr()
        assert dispatch(["goal", "bogus"]) == 2
        assert capsys.readouterr().out == ""


class TestJsonSwitchWithAValue:
    def test_json_plus_json_equals_bad_prints_one_error_object(
        self, goal: GoalRunner, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        goal.target(ENFORCE)
        capsys.readouterr()
        src = str(repo.root / "src" / "app")
        with pytest.raises(SystemExit) as stop:
            dispatch(["goal", "show", src, "--json", "--json=bad"])
        assert stop.value.code == 2
        captured = capsys.readouterr()
        assert _error_of(captured.out)
        assert "--json" in captured.err

    def test_json_equals_bad_alone_is_not_a_json_request(
        self, goal: GoalRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        goal.target(ENFORCE)
        capsys.readouterr()
        with pytest.raises(SystemExit) as stop:
            dispatch(["goal", "show", "--json=bad"])
        assert stop.value.code == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "--json" in captured.err


class TestTokensAfterDoubleDashArePositional:
    def test_source_named_json_after_double_dash_is_not_a_json_request(
        self, goal: GoalRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        goal.target(ENFORCE)
        capsys.readouterr()
        code = dispatch(["goal", "show", "--", "--json"])
        captured = capsys.readouterr()
        assert code == 2
        assert captured.out == ""
        assert "Not found" in captured.err

    def test_json_before_double_dash_still_prints_the_error_object(
        self, goal: GoalRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        goal.target(ENFORCE)
        capsys.readouterr()
        code = dispatch(["goal", "show", "--json", "--", "nowhere"])
        assert code == 2
        assert "Not found" in _error_of(capsys.readouterr().out)
