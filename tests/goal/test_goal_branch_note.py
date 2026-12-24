"""The note on a module's branches comes from the parse that scored it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main as dispatch
from oo_ratchet.core.domain.remedies import METRIC_ADVICE
from oo_ratchet.oo.tree import Scorer

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from tests.layers_repo import LayersRepo

HEAD = "from __future__ import annotations\n\n\n"
BRANCHY = (
    HEAD
    + "def f(x: int) -> int:\n"
    + "    if x == 1:\n        x += 1\n" * 12
    + "    return x\n"
)


def test_a_symlinked_module_is_reported_from_a_subdirectory(
    repo: LayersRepo,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    outside = tmp_path_factory.mktemp("outside") / "ext.py"
    outside.write_text(BRANCHY)
    repo.write("pyproject.toml", "[tool.oo-ratchet.goal.oo]\nallow = 0\n")
    (repo.root / "src" / "app" / "ext.py").symlink_to(outside)
    monkeypatch.chdir(repo.root / "src")
    capsys.readouterr()
    assert dispatch(["goal", "show", "app", "--all"]) == 0
    assert "`f` (line 4) has 13" in " ".join(capsys.readouterr().out.split())


def test_a_file_saved_half_edited_after_scoring_keeps_its_note(tmp_path: Path) -> None:
    module = tmp_path / "m.py"
    module.write_text(BRANCHY)
    scorer = Scorer(tmp_path, tmp_path)
    module.write_text("def broken(")
    assert "`f` (line 4) has 13" in scorer.branches("m.py")


def test_no_metric_advice_quotes_a_limit_a_file_may_override() -> None:
    assert "15" not in METRIC_ADVICE["public_names"]
    assert "10" not in METRIC_ADVICE["efferent_coupling"]


def test_a_complexity_problem_names_its_functions_once(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", "[tool.oo-ratchet.goal.oo]\nallow = 0\n")
    repo.write("src/app/big.py", BRANCHY)
    capsys.readouterr()
    dispatch(["goal", "show", str(repo.root / "src" / "app"), "--all"])
    text = " ".join(capsys.readouterr().out.split())
    assert "max_complexity is 13" in text
    assert text.count("`f` (line 4) has 13") == 1


def test_the_working_rules_are_a_list(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", "[tool.oo-ratchet.goal.oo]\nallow = 0\n")
    repo.write("src/app/big.py", BRANCHY)
    capsys.readouterr()
    dispatch(["goal", "show", str(repo.root / "src" / "app")])
    out = capsys.readouterr().out.splitlines()
    assert "Keep the change when all of these are true:" in out
    assert "- The repository's checks pass." in out


def test_the_rules_check_the_cause_itself_not_its_place_in_the_list(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A fix half done can fall below the three shown and still be open."""
    repo.write("pyproject.toml", "[tool.oo-ratchet.goal.oo]\nallow = 0\n")
    repo.write("src/app/big.py", BRANCHY)
    capsys.readouterr()
    dispatch(["goal", "show", str(repo.root / "src" / "app")])
    text = " ".join(capsys.readouterr().out.split())
    assert "Number 1 is cleared: this command with --cause" in text
    assert "Or the change is a trade: it removed a gap of a lower tier number" in text
    assert "gone from the list" not in text
