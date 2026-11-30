"""``design --base-ref`` replaces ``--shadow-check``, which is no longer accepted."""

from __future__ import annotations

from pathlib import Path

import pytest

from oo_ratchet.__main__ import main
from tests.design.test_design_shadow import repo as repo
from tests.design.test_design_shadow import seed, write

LONG = "x = 0\n" * 401


def design(repo: Path, *flags: str) -> int:
    return main(["design", str(repo / "pkg"), *flags])


@pytest.fixture
def changed(repo: Path) -> Path:
    seed(repo, {"model.py": "def _f(): return 1\n"})
    write(repo, {"model.py": LONG})
    return repo


def test_base_ref_reports_only_findings_the_change_adds(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "--base-ref", "base", "--json") == 0
    captured = capsys.readouterr()
    assert not captured.err
    assert "size-cap" in captured.out


def test_text_report_heading_names_the_base_ref(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "--base-ref", "base") == 0
    assert capsys.readouterr().out.startswith("would-fail: tier0 (base-ref; advisory)")


def test_shadow_check_is_rejected_as_an_unknown_flag(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        design(changed, "--shadow-check", "base")
    assert raised.value.code == 2
    assert "unrecognized arguments: --shadow-check" in capsys.readouterr().err


def test_enforce_with_base_ref_blocks_an_added_finding(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "--base-ref", "base", "--enforce") == 1
    assert "--enforce" in capsys.readouterr().err


def test_enforce_without_a_base_exits_two(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "--enforce") == 2
    assert "--enforce needs --base-ref" in capsys.readouterr().err
