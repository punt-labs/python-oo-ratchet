"""``goal show`` for the suppressions target: the allowed count and the gauge."""

from __future__ import annotations

import json
import os
import subprocess
from typing import TYPE_CHECKING, Self

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.domain.tallies import Tally
from oo_ratchet.goal.gateinput import SuppressionsGauge
from oo_ratchet.suppression.gateinput import suppression_report
from tests.conftest import GitSandbox
from tests.layers_repo import PYPROJECT, LayersRepo
from tests.programs import program

if TYPE_CHECKING:
    from pathlib import Path

SUPPRESSED = (
    'import os  # noqa: F401\nimport sys  # noqa: F401\nX: int = "a"  # type: ignore\n'
)
FIXED_KERNEL = "import app.kernel\n"
LAYERS = '[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 0\n'


def _suppressions(allow: int, mode: str = "enforce") -> str:
    head = "[tool.oo-ratchet.goal.suppressions]"
    return f'\n{head}\nmode = "{mode}"\nallow = {allow}\n'


class GoalRunner:
    """Run ``goal show`` through the real dispatcher and capture both streams."""

    _repo: LayersRepo
    _out: pytest.CaptureFixture[str]

    def __new__(cls, repo: LayersRepo, out: pytest.CaptureFixture[str]) -> Self:
        self = super().__new__(cls)
        self._repo = repo
        self._out = out
        return self

    def target(self, goal_toml: str, *, layers: bool = True) -> None:
        """Write the pyproject with ``goal_toml``; ``layers`` keeps the layer table."""
        base = PYPROJECT if layers else ""
        self._repo.write("pyproject.toml", base + "\n" + goal_toml)

    def show(self) -> tuple[int, str, str]:
        """Return the exit code, stdout and stderr of ``goal show``."""
        self._out.readouterr()
        code = dispatch(["goal", "show", str(self._repo.root / "src" / "app")])
        captured = self._out.readouterr()
        return code, captured.out, captured.err


@pytest.fixture
def goal(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> GoalRunner:
    """Return a runner over a sandbox whose ``service`` module holds 3 suppressions."""
    repo.edit("kernel", FIXED_KERNEL)
    repo.edit("service", FIXED_KERNEL + SUPPRESSED)
    return GoalRunner(repo, capsys)


class TestAllowCount:
    def test_goal_suppressions_allow_count(self, goal: GoalRunner) -> None:
        goal.target(_suppressions(2), layers=False)
        code, out, err = goal.show()
        assert (code, err) == (1, "")
        assert "NOT MET" in out
        assert "1 gap remains (tier 0: 0, tier 1: 0, tier 2: 1)" in out
        assert "suppressions check has 3 (2 allowed); it is enforced." in out

    def test_count_within_allow_is_met_and_exits_0(self, goal: GoalRunner) -> None:
        goal.target(_suppressions(3), layers=False)
        code, out, _ = goal.show()
        assert code == 0
        assert "suppressions check has 3 gaps, 3 allowed" in out
        assert "NOT MET" not in out

    def test_advise_mode_exits_0_when_over(self, goal: GoalRunner) -> None:
        goal.target(_suppressions(0, "advise"), layers=False)
        code, out, _ = goal.show()
        assert code == 0
        assert "NOT MET" in out
        assert "advisory" in out

    def test_a_suppression_free_package_is_met_at_zero(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.edit("service", FIXED_KERNEL)
        goal.target(_suppressions(0), layers=False)
        code, out, _ = goal.show()
        assert code == 0
        assert "suppressions check has 0 gaps, 0 allowed" in out


class TestJson:
    def test_suppressions_render_with_count_and_excess(
        self, goal: GoalRunner, capsys: pytest.CaptureFixture[str]
    ) -> None:
        goal.target(_suppressions(2), layers=False)
        capsys.readouterr()
        src = str(goal._repo.root / "src" / "app")
        code = dispatch(["goal", "show", src, "--json"])
        data = json.loads(capsys.readouterr().out)
        assert code == 1
        [target] = [t for t in data["targets"] if t["check"] == "suppressions"]
        assert (target["count"], target["excess"], target["allow"]) == (3, 1, 2)
        assert target["met"] is False
        assert target["mode"] == "enforce"


class TestWithLayers:
    def test_both_targets_are_reported_and_the_unmet_one_sets_the_exit(
        self, goal: GoalRunner
    ) -> None:
        goal.target(LAYERS + _suppressions(2))
        code, out, _ = goal.show()
        assert code == 1
        assert "layers check has 0 (0 allowed)" in out
        assert "suppressions check has 3 (2 allowed)" in out

    def test_layers_alone_does_not_report_suppressions(self, goal: GoalRunner) -> None:
        goal.target(LAYERS)
        code, out, _ = goal.show()
        assert code == 0
        assert "suppressions" not in out


class TestBadInput:
    def test_negative_allow_exits_2(self, goal: GoalRunner) -> None:
        goal.target("[tool.oo-ratchet.goal.suppressions]\nallow = -1\n", layers=False)
        code, out, err = goal.show()
        assert (code, out) == (2, "")
        assert "suppressions" in err
        assert "allow" in err

    def test_unknown_key_exits_2(self, goal: GoalRunner) -> None:
        goal.target("[tool.oo-ratchet.goal.suppressions]\nlimit = 1\n", layers=False)
        code, _, err = goal.show()
        assert code == 2
        assert "limit" in err

    def test_goal_table_with_mode_only_declares_no_target(
        self, goal: GoalRunner
    ) -> None:
        goal.target('[tool.oo-ratchet.goal]\nmode = "enforce"\n', layers=False)
        code, _, err = goal.show()
        assert code == 2
        assert "declare at least one target" in err


class TestGauge:
    def test_one_gap_per_suppression_with_the_category_as_rule(self) -> None:
        tally = Tally(
            {"noqa": 2, "type: ignore": 1},
            {"src/a.py": {"noqa": 2}, "src/b.py": {"type: ignore": 1}},
        )
        gaps = SuppressionsGauge(tally).gaps()
        assert len(gaps) == 3
        assert {g.tier for g in gaps} == {2}
        assert sorted(g.key for g in gaps) == [
            ("suppressions", "noqa", "src/a.py", ""),
            ("suppressions", "noqa", "src/a.py", ""),
            ("suppressions", "type: ignore", "src/b.py", ""),
        ]

    def test_per_file_ignores_count_as_gaps_keyed_by_their_pattern(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.edit("service", FIXED_KERNEL)
        ignores = '[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["S101", "D"]\n'
        goal.target(ignores + _suppressions(0), layers=False)
        code, out, _ = goal.show()
        assert code == 1
        assert "2 gaps remain" in out
        tally = suppression_report(repo.root / "src" / "app", repo.root).tally
        keys = [g.key for g in SuppressionsGauge(tally).gaps()]
        assert keys == [("suppressions", "per_file_ignores", "tests/*", "")] * 2

    def test_an_empty_tally_has_no_gaps_and_names_its_check(self) -> None:
        gauge = SuppressionsGauge(Tally({}, {}))
        assert gauge.gaps() == ()
        assert gauge.check == "suppressions"


class TestAcceptedIgnores:
    """``accept`` names per-file ignores the repository keeps on purpose."""

    IGNORES = '[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["S101", "D"]\n'
    ACCEPT = '\n[tool.oo-ratchet.goal.suppressions.accept]\n"tests/*" = ["S101"]\n'

    def test_an_accepted_pair_is_not_a_gap_and_its_sibling_stays(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.edit("service", FIXED_KERNEL)
        goal.target(self.IGNORES + _suppressions(1) + self.ACCEPT, layers=False)
        code, out, _ = goal.show()
        assert code == 0
        assert "the suppressions check has 1 gaps, 1 allowed" in out

    def test_without_accept_every_pair_is_still_a_gap(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.edit("service", FIXED_KERNEL)
        goal.target(self.IGNORES + _suppressions(1), layers=False)
        code, out, _ = goal.show()
        assert code == 1
        assert "suppressions check has 2 (1 allowed)" in out

    def test_accepting_a_pair_the_config_does_not_ignore_exits_2(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.edit("service", FIXED_KERNEL)
        accept = '\n[tool.oo-ratchet.goal.suppressions.accept]\n"tests/*" = ["T20"]\n'
        goal.target(self.IGNORES + _suppressions(1) + accept, layers=False)
        code, _, err = goal.show()
        assert code == 2
        assert "tests/*" in err
        assert "T20" in err

    def test_the_gate_still_counts_an_accepted_ignore(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.edit("service", FIXED_KERNEL)
        goal.target(self.IGNORES + _suppressions(1) + self.ACCEPT, layers=False)
        tally = suppression_report(repo.root / "src" / "app", repo.root).tally
        assert tally.total == 2


class TestProjectRoot:
    """The goal counts what ``suppressions`` counts: root is the git root."""

    IGNORES = '[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["S101", "D"]\n'

    def _nested(self, repo: LayersRepo, root_toml: str, nested_toml: str) -> None:
        repo.write("pyproject.toml", root_toml)
        repo.write("pkg/pyproject.toml", nested_toml)
        repo.write("pkg/src/app/__init__.py", "")

    def _show(self, out: pytest.CaptureFixture[str]) -> tuple[int, str]:
        out.readouterr()
        code = dispatch(["goal", "show", "pkg/src/app"])
        return code, out.readouterr().out

    def test_root_per_file_ignores_count_for_a_nested_package(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._nested(repo, self.IGNORES, _suppressions(0))
        code, text = self._show(capsys)
        assert code == 1
        assert "2 gaps remain" in text

    def test_nested_per_file_ignores_count_too(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._nested(repo, "", self.IGNORES + _suppressions(0))
        code, text = self._show(capsys)
        assert code == 1
        assert "2 gaps remain" in text

    def test_accept_names_a_nested_config_with_its_path(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        accept = (
            "\n[tool.oo-ratchet.goal.suppressions.accept]\n"
            '"pkg/pyproject.toml:tests/*" = ["S101"]\n'
        )
        self._nested(repo, "", self.IGNORES + _suppressions(1) + accept)
        code, text = self._show(capsys)
        assert code == 0
        assert "1 gaps, 1 allowed" in text


class TestMalformedIgnores:
    def test_non_list_per_file_ignore_exits_2_as_bad_input(
        self, goal: GoalRunner
    ) -> None:
        bad = '[tool.ruff.lint.per-file-ignores]\n"tests/*" = "S101"\n'
        goal.target(bad + _suppressions(0), layers=False)
        code, out, err = goal.show()
        assert (code, out) == (2, "")
        assert err.startswith("oo-ratchet goal show: error:")
        assert "unexpectedly" not in err


ROOT_ONLY = pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="permissions are not enforced"
)


class TestIncompleteScan:
    """A scan that did not see every file is no answer, never "met"."""

    def test_directory_without_python_files_exits_2(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo.write("empty/notes.txt", "no python here\n")
        repo.write("pyproject.toml", _suppressions(0))
        capsys.readouterr()
        code = dispatch(["goal", "show", str(repo.root / "empty")])
        out = capsys.readouterr()
        assert (code, out.out) == (2, "")
        assert "no Python files under" in out.err

    def test_directory_without_python_files_prints_the_json_error(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo.write("empty/notes.txt", "no python here\n")
        repo.write("pyproject.toml", _suppressions(0))
        capsys.readouterr()
        code = dispatch(["goal", "show", str(repo.root / "empty"), "--json"])
        body = json.loads(capsys.readouterr().out)
        assert code == 2
        assert list(body) == ["error"]
        assert "no Python files under" in body["error"]

    @ROOT_ONLY
    def test_unreadable_subdirectory_exits_2_naming_it(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.write("src/app/locked/inner.py", "X = 1  # noqa\n")
        goal.target(_suppressions(0), layers=False)
        hidden = repo.root / "src" / "app" / "locked"
        hidden.chmod(0)
        try:
            code, out, err = goal.show()
        finally:
            hidden.chmod(0o755)
        assert (code, out) == (2, "")
        assert "locked" in err
        assert "incomplete" in err

    @ROOT_ONLY
    def test_unreadable_subdirectory_prints_the_json_error(
        self, goal: GoalRunner, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo.write("src/app/locked/inner.py", "X = 1  # noqa\n")
        goal.target(_suppressions(0), layers=False)
        hidden = repo.root / "src" / "app" / "locked"
        hidden.chmod(0)
        try:
            capsys.readouterr()
            code = dispatch(["goal", "show", str(repo.root / "src" / "app"), "--json"])
            body = json.loads(capsys.readouterr().out)
        finally:
            hidden.chmod(0o755)
        assert code == 2
        assert "locked" in body["error"]


class TestInvalidPython:
    """The gate over-counts a file it cannot tokenize; the goal refuses it."""

    def test_untokenizable_file_exits_2_naming_it(
        self, goal: GoalRunner, repo: LayersRepo
    ) -> None:
        repo.write("src/app/broken.py", 'X = """unterminated\n')
        goal.target(_suppressions(0), layers=False)
        code, out, err = goal.show()
        assert (code, out) == (2, "")
        assert "broken.py" in err
        assert "incomplete" in err

    def test_untokenizable_file_prints_the_json_error(
        self, goal: GoalRunner, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo.write("src/app/broken.py", 'X = """unterminated\n')
        goal.target(_suppressions(0), layers=False)
        capsys.readouterr()
        code = dispatch(["goal", "show", str(repo.root / "src" / "app"), "--json"])
        body = json.loads(capsys.readouterr().out)
        assert code == 2
        assert "broken.py" in body["error"]


class TestSelectedCheckout:
    """The count and the allowance come from the checkout of the source."""

    def _other(self, tmp_path: Path, goal_toml: str) -> Path:
        other = tmp_path / "other"
        (other / "src" / "app").mkdir(parents=True)
        (other / "src" / "app" / "__init__.py").write_text("")
        ignores = '[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["S101", "D"]\n'
        (other / "pyproject.toml").write_text(ignores + goal_toml)
        subprocess.run([program("git"), "init", "-q", str(other)], check=True)
        return other

    def test_ignores_of_the_selected_checkout_are_counted(
        self,
        repo: LayersRepo,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        other = self._other(tmp_path, _suppressions(0))
        capsys.readouterr()
        code = dispatch(["goal", "show", str(other / "src" / "app")])
        out = capsys.readouterr().out
        assert repo.root != other
        assert code == 1
        assert "2 gaps remain" in out

    def test_ignores_of_the_callers_checkout_are_not_counted(
        self,
        repo: LayersRepo,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        repo.write("pyproject.toml", TestProjectRoot.IGNORES)
        other = self._other(tmp_path, _suppressions(0))
        (other / "pyproject.toml").write_text(_suppressions(0))
        capsys.readouterr()
        code = dispatch(["goal", "show", str(other / "src" / "app")])
        assert code == 0


class TestNestedCheckoutWithoutPyproject:
    """A submodule without its own pyproject belongs to the project above it.

    An independent repository nested inside the project (a ``.git`` directory)
    does not: its policy is never read from above its root.
    """

    def test_parent_ignores_are_counted_for_a_submodule(
        self,
        repo: LayersRepo,
        tmp_path_factory: pytest.TempPathFactory,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        repo.write("pyproject.toml", TestProjectRoot.IGNORES + _suppressions(0))
        repo.commit()
        origin = GitSandbox(tmp_path_factory.mktemp("origin"))
        origin.write("src/app/__init__.py", "")
        origin.commit("sub")
        sandbox = GitSandbox(repo.root)  # re-running git init keeps the history
        assert (sandbox.add_submodule(origin, "sub") / ".git").is_file()
        capsys.readouterr()
        code = dispatch(["goal", "show", str(repo.root / "sub" / "src" / "app")])
        out = capsys.readouterr().out
        assert code == 1
        assert "2 gaps remain" in out

    def test_parent_goal_is_not_read_for_an_independent_nested_repo(
        self, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        repo.write("pyproject.toml", TestProjectRoot.IGNORES + _suppressions(0))
        repo.write("sub/src/app/__init__.py", "")
        subprocess.run(
            [program("git"), "init", "-q", str(repo.root / "sub")], check=True
        )
        capsys.readouterr()
        code = dispatch(["goal", "show", str(repo.root / "sub" / "src" / "app")])
        captured = capsys.readouterr()
        assert code == 2
        assert "gaps remain" not in captured.out
        assert "no pyproject.toml found" in captured.err
