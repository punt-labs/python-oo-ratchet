"""The two errors a new repository hits first say what to do next.

A repository with no goal table, and one that passes two packages to one
command, each got an error that named the problem and no fix.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

HEAD = "from __future__ import annotations\n"


@pytest.fixture
def two_packages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project holding two separate top-level packages and no settings."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "shop"\n')
    for package in ("src/shop", "packages/tools/src/shop_tools"):
        (tmp_path / package).mkdir(parents=True)
        (tmp_path / package / "__init__.py").write_text(HEAD)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.usefixtures("two_packages")
def test_no_goal_table_says_which_table_to_add(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["goal", "show", "src/shop"]) == 2
    err = capsys.readouterr().err
    assert "no [tool.oo-ratchet.goal] table" in err
    assert "[tool.oo-ratchet.goal.oo]" in err
    assert "allow = 0" in err
    assert "layers, design, design-advisory, oo, coupling, suppressions" in err


@pytest.mark.usefixtures("two_packages")
def test_two_packages_in_one_command_says_both_ways_out(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(["oo", "show", "src/shop", "packages/tools/src/shop_tools"])
    assert code == 2
    err = capsys.readouterr().err
    assert "multiple roots need --namespace or configured namespace" in err
    assert "once for each package" in err
    assert "directories of one package" in err
