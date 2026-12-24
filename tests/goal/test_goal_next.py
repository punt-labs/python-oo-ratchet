"""``goal show --next N`` and ``--cause ID`` through the real dispatcher."""

from __future__ import annotations

from importlib import resources
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.domain.causes import Cause
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.remedies import Remedies
from tests.layers_repo import PYPROJECT, LayersRepo

if TYPE_CHECKING:
    from pathlib import Path

ADVISE = "\n[tool.oo-ratchet.goal.layers]\nallow = 0\n"
ENFORCE = '\n[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 0\n'
TWO_EDGES = "import app.service\nimport app.cli\n"
SERVICE_UP = "import app.kernel\nimport app.cli\n"
SERVICE_EDGE = "layers:edge:kernel:app.service"
CLI_EDGE = "layers:edge:kernel:app.cli"
UP_EDGE = "layers:edge:service:app.cli"


@pytest.fixture
def broken(repo: LayersRepo) -> LayersRepo:
    """Return a repo with three forbidden imports, one cause each."""
    repo.edit("kernel", TWO_EDGES)
    repo.edit("service", SERVICE_UP)
    repo.write("pyproject.toml", PYPROJECT + ENFORCE)
    return repo


def show(
    repo: LayersRepo, out: pytest.CaptureFixture[str], *args: str
) -> tuple[int, str, str]:
    """Return exit code, stdout and stderr of ``goal show`` on the repo."""
    out.readouterr()
    src: Path = repo.root / "src" / "app"
    code = dispatch(["goal", "show", str(src), *args])
    captured = out.readouterr()
    return code, captured.out, captured.err


class TestNext:
    def test_next_3_lists_ranked_fixes_with_cause_ids(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, _ = show(broken, capsys, "--next", "3")
        assert code == 1
        assert "Fix these next, in this order:" in out
        order = [out.index(c) for c in (CLI_EDGE, SERVICE_EDGE, UP_EDGE)]
        assert order == sorted(order)
        assert "(cause: layers:edge:kernel:app.cli)" in out

    def test_next_1_says_how_many_causes_are_not_shown(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, out, _ = show(broken, capsys, "--next", "1")
        assert CLI_EDGE in out
        assert SERVICE_EDGE not in out
        assert "2 more causes are not shown; run with --all to list them." in out

    def test_default_lists_three_and_all_lists_every_cause(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, out, _ = show(broken, capsys)
        assert UP_EDGE in out
        assert "not shown" not in out
        _, out_all, _ = show(broken, capsys, "--all")
        assert UP_EDGE in out_all

    def test_two_rules_with_one_fix_say_it_once(self) -> None:
        gaps = tuple(
            Gap("coupling", rule, "app/a.py", "", 2, "")
            for rule in ("avg_lcom", "max_lcom")
        )
        advice = Remedies().advice(Cause("coupling:app/a.py", gaps))
        assert advice.count("it is more than one class") == 1
        assert advice.count("to see it") == 1

    def test_footer_lowers_an_allowance_only_from_the_whole_gated_source(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, out, _ = show(broken, capsys)
        text = " ".join(out.split())
        assert "counted over every source the repository's gates scan" in text
        guide = resources.files("oo_ratchet.goal").joinpath("improve.md")
        steps = " ".join(guide.read_text(encoding="utf-8").split())
        assert "If SOURCE_DIR is narrower than that, lower nothing" in steps

    def test_a_trade_may_not_push_a_met_check_over_its_allowance(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, out, _ = show(broken, capsys)
        rule = "no check that was within its allow"
        assert rule in " ".join(out.split())
        guide = resources.files("oo_ratchet.goal").joinpath("improve.md")
        assert rule in " ".join(guide.read_text(encoding="utf-8").split())

    def test_footer_keeps_its_sentences_apart(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, out, _ = show(broken, capsys)
        assert "in the commit message. Do not open" in " ".join(out.split())

    def test_footer_names_the_configured_trade_cap(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, out, _ = show(broken, capsys)
        assert "no more than the trade cap (5 here)" in " ".join(out.split())
        broken.write(
            "pyproject.toml",
            PYPROJECT + "\n[tool.oo-ratchet.goal]\ntrade-cap = 2\n" + ENFORCE,
        )
        _, out, _ = show(broken, capsys)
        assert "trade cap (2 here)" in " ".join(out.split())

    def test_met_goal_lists_no_fixes(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        broken.edit("kernel", "")
        broken.edit("service", "")
        code, out, _ = show(broken, capsys)
        assert code == 0
        assert "Fix these" not in out

    def test_a_met_goal_still_lists_the_debt_it_allows(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        tolerant = '\n[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 3\n'
        broken.write("pyproject.toml", PYPROJECT + tolerant)
        code, out, _ = show(broken, capsys, "--next", "1")
        assert code == 0
        assert "The goal is met" in out
        assert "3 allowed gaps remain" in out
        assert "Fix these next, in this order:" in out
        assert CLI_EDGE in out

    @pytest.mark.parametrize("bad", ["0", "-1"])
    def test_next_below_1_exits_2(
        self, bad: str, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, err = show(broken, capsys, "--next", bad)
        assert (code, out) == (2, "")
        assert "--next must be 1 or more" in err

    def test_next_that_is_not_a_number_is_a_usage_error(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, err = show(broken, capsys, "--next", "x")
        assert (code, out) == (2, "")
        assert "Invalid value for '--next'" in err


class TestCause:
    def test_existing_cause_is_reported_and_enforce_exits_1(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, _ = show(broken, capsys, "--cause", SERVICE_EDGE)
        assert code == 1
        assert SERVICE_EDGE in out
        assert "app.kernel" in out
        assert CLI_EDGE not in out

    def test_existing_cause_in_advise_mode_exits_0(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        broken.write("pyproject.toml", PYPROJECT + ADVISE)
        code, out, _ = show(broken, capsys, "--cause", SERVICE_EDGE)
        assert code == 0
        assert SERVICE_EDGE in out

    def test_cleared_cause_exits_0(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, _ = show(broken, capsys, "--cause", "layers:edge:kernel:app.gone")
        assert code == 0
        assert "cleared" in out
        assert "The module app.gone is no longer in the tree." in out

    def test_cleared_cause_of_a_module_that_exists_does_not_say_it_is_gone(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, out, _ = show(broken, capsys, "--cause", "layers:edge:kernel:app.kernel")
        assert "cleared" in out
        assert "no longer in the tree" not in out

    def test_next_and_all_together_are_refused(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, err = show(broken, capsys, "--next", "2", "--all")
        assert (code, out) == (2, "")
        assert "--next and --all cannot be combined" in err

    @pytest.mark.parametrize(
        "cause",
        ["nonsense", "layers:", "layers:edge:kernel", "oo:src/a.py", "bogus:x:y"],
    )
    def test_unknown_cause_exits_2_with_a_message_on_stderr(
        self, cause: str, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, err = show(broken, capsys, "--cause", cause)
        assert (code, out) == (2, "")
        assert "unknown cause" in err
        assert cause in err

    def test_cause_with_next_is_refused(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, _, err = show(broken, capsys, "--cause", CLI_EDGE, "--next", "2")
        assert code == 2
        assert "--cause" in err


class TestRingNames:
    def test_misspelled_ring_is_a_usage_error_not_a_cleared_cause(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, err = show(
            broken, capsys, "--cause", "layers:edge:kernal:app.service"
        )
        assert (code, out) == (2, "")
        assert "unknown cause id" in err
        assert "kernal" in err

    def test_declared_ring_with_no_gaps_is_cleared(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, _ = show(broken, capsys, "--cause", "layers:edge:cli:app.service")
        assert code == 0
        assert "cleared" in out

    def test_undeclared_ring_message_says_what_to_do(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, _, err = show(broken, capsys, "--cause", "layers:edge:kernal:app.service")
        assert "not declared (removed or misspelled)" in err
        assert "oo-ratchet goal show" in err


class TestEmptyLayerTable:
    EMPTY = "[tool.oo-ratchet.layers]\n"

    def _write(self, repo: LayersRepo) -> None:
        repo.write("pyproject.toml", self.EMPTY + ENFORCE)

    def test_any_edge_ring_is_unknown_when_no_layer_is_declared(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._write(broken)
        code, out, err = show(broken, capsys, "--cause", "layers:edge:x:y")
        assert (code, out) == (2, "")
        assert "not declared" in err

    def test_a_real_ring_with_no_gaps_is_still_cleared(
        self, broken: LayersRepo, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, _ = show(broken, capsys, "--cause", "layers:edge:cli:app.service")
        assert code == 0
        assert "cleared" in out
