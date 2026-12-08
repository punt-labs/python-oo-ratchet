"""Reading `[tool.oo-ratchet]` stops at an independent repository's root."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main
from oo_ratchet.gate_options import GateOptions
from oo_ratchet.source_set import SourceSelection

if TYPE_CHECKING:
    import pytest

OUTER_CONFIG = '[tool.oo-ratchet]\nnamespace = "app"\nroots = ["src/app"]\n'


def _outer_and_inner(tmp_path: Path) -> Path:
    (tmp_path / "pyproject.toml").write_text(OUTER_CONFIG, encoding="utf-8")
    (tmp_path / "src/app").mkdir(parents=True)
    (tmp_path / "src/app/mod.py").write_text("", encoding="utf-8")
    inner = tmp_path / "inner"
    inner.mkdir()
    return inner


def test_config_above_a_git_directory_is_not_adopted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inner = _outer_and_inner(tmp_path)
    (inner / ".git").mkdir()
    monkeypatch.chdir(inner)
    assert main(["oo", "show"]) == 2


def test_a_git_file_naming_no_gitdir_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A ``.git`` file that git cannot classify is never read as a submodule."""
    inner = _outer_and_inner(tmp_path)
    (inner / ".git").write_text("gitdir: ../elsewhere\n", encoding="utf-8")
    monkeypatch.chdir(inner)
    assert main(["oo", "show"]) == 2
    assert str(inner / ".git") in capsys.readouterr().err


def test_config_is_found_without_a_git_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inner = _outer_and_inner(tmp_path)
    monkeypatch.chdir(inner)
    selection = GateOptions.select(None, None)
    assert isinstance(selection, SourceSelection)
    assert selection.namespace == "app"


def test_config_beside_the_git_directory_is_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _outer_and_inner(tmp_path)
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path / "inner")
    selection = GateOptions.select(None, None)
    assert isinstance(selection, SourceSelection)
    assert selection.namespace == "app"
