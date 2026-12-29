"""A committed opt-out keeps ``oo-ratchet`` off until a person lifts it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

PROJECT = ("--scope", "project")
OPT_OUT = ".punt-labs/oo-ratchet/opt-out"
MARKER = ".punt-labs/oo-ratchet/enabled"


@pytest.fixture
def root(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a fresh repository, made the working directory."""
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox.root


def test_disable_opt_out_removes_the_marker_and_records_the_choice(
    root: Path,
) -> None:
    assert main(["enable", *PROJECT]) == 0
    assert main(["disable", *PROJECT, "--opt-out"]) == 0
    assert (root / OPT_OUT).is_file()
    assert not (root / MARKER).exists()
    assert not (root / "CLAUDE.md").exists()


@pytest.mark.parametrize("scope", ["local", "project"])
def test_enable_stops_while_the_opt_out_exists(
    root: Path, scope: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / OPT_OUT).parent.mkdir(parents=True)
    (root / OPT_OUT).write_text("not here\n")
    assert main(["enable", "--scope", scope]) == 2
    err = capsys.readouterr().err
    assert OPT_OUT in err
    assert "enable --scope project --clear-opt-out" in err
    assert sorted(path.name for path in root.iterdir()) == [".git", ".punt-labs"]
    assert (root / OPT_OUT).read_text() == "not here\n"


def test_clear_opt_out_removes_it_and_enables(root: Path) -> None:
    assert main(["disable", *PROJECT, "--opt-out"]) == 0
    assert main(["enable", *PROJECT, "--clear-opt-out"]) == 0
    assert not (root / OPT_OUT).exists()
    assert (root / MARKER).is_file()


@pytest.mark.parametrize(
    "words", [["disable", "--opt-out"], ["enable", "--clear-opt-out"]]
)
def test_the_opt_out_is_a_project_choice(
    root: Path, words: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(words) == 2
    assert "--scope project" in capsys.readouterr().err
    assert sorted(path.name for path in root.iterdir()) == [".git"]
