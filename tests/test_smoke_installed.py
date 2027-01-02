"""The installed-package smoke test passes a working command and no other."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests.smoke_installed import main

pytestmark = pytest.mark.slow


def _fake(folder: Path, body: str) -> str:
    """An executable that stands in for a broken install."""
    command = folder / "oo-ratchet"
    command.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    command.chmod(0o755)
    return str(command)


def test_the_installed_command_gates_the_sample_project(
    capsys: pytest.CaptureFixture[str],
) -> None:
    command = Path(sys.executable).parent / "oo-ratchet"
    assert main([str(command)]) == 0, capsys.readouterr().err


def test_a_command_that_only_starts_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([_fake(tmp_path, "print('usage')")]) == 1
    assert "not 1" in capsys.readouterr().err


def test_a_command_that_crashes_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([_fake(tmp_path, "raise SystemExit(3)")]) == 1
    assert "exited 3" in capsys.readouterr().err


def test_a_missing_command_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["oo-ratchet-not-installed"]) == 1
    assert "is not installed" in capsys.readouterr().err
