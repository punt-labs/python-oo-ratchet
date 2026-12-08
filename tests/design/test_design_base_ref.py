"""``design diff --base-ref`` replaces ``--shadow-check``, now refused."""

from __future__ import annotations

from pathlib import Path

import pytest

from oo_ratchet.__main__ import main
from tests.design.test_design_shadow import repo as repo
from tests.design.test_design_shadow import seed, write

LONG = "x = 0\n" * 401


def design(repo: Path, verb: str, *flags: str) -> int:
    return main(["design", verb, str(repo / "pkg"), *flags])


@pytest.fixture
def changed(repo: Path) -> Path:
    seed(repo, {"model.py": "def _f(): return 1\n"})
    write(repo, {"model.py": LONG})
    return repo


def test_base_ref_reports_only_findings_the_change_adds(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "diff", "--base-ref", "base", "--json") == 0
    captured = capsys.readouterr()
    assert not captured.err
    assert "size-cap" in captured.out


def test_text_report_heading_names_the_base_ref(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "diff", "--base-ref", "base") == 0
    assert capsys.readouterr().out.startswith("would-fail: tier0 (base-ref; advisory)")


def test_shadow_check_is_rejected_as_an_unknown_flag(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "diff", "--shadow-check", "base") == 2
    output = capsys.readouterr()
    assert not output.out
    assert "oo-ratchet: error: No such option: --shadow-check" in output.err


def test_check_with_base_ref_blocks_an_added_finding(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "check", "--base-ref", "base") == 1
    assert "oo-ratchet design check: 1 added gate-capable finding(s)" in (
        capsys.readouterr().err
    )


def test_check_without_a_base_exits_two(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "check") == 2
    assert "Missing option '--base-ref'" in capsys.readouterr().err


def test_enforce_is_rejected_as_an_unknown_flag(
    changed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert design(changed, "diff", "--base-ref", "base", "--enforce") == 2
    output = capsys.readouterr()
    assert not output.out
    assert "oo-ratchet: error: No such option: --enforce" in output.err
