"""The installed-package smoke test passes a working command and no other."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from oo_ratchet import __version__
from tests.smoke_installed import main

_INSTALLED = str(Path(sys.executable).parent / "oo-ratchet")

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
    assert main([_INSTALLED, __version__]) == 0, capsys.readouterr().err


def test_a_command_that_only_starts_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    says = f"print('oo-ratchet {__version__}')"
    assert main([_fake(tmp_path, says), __version__]) == 1
    assert "not 1" in capsys.readouterr().err


def test_a_command_that_crashes_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([_fake(tmp_path, "raise SystemExit(3)"), __version__]) == 1
    assert "exited 3" in capsys.readouterr().err


def test_a_missing_command_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["oo-ratchet-not-installed", __version__]) == 1
    assert "is not installed" in capsys.readouterr().err


def test_another_version_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([_INSTALLED, "0.0.0"]) == 1
    assert "0.0.0" in capsys.readouterr().err


def test_an_install_that_deposits_no_guide_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = (
        "import os, sys\n"
        "if sys.argv[1] == 'enable':\n"
        "    raise SystemExit(0)\n"
        f"os.execv({_INSTALLED!r}, [{_INSTALLED!r}, *sys.argv[1:]])"
    )
    assert main([_fake(tmp_path, body), __version__]) == 1
    assert "guide" in capsys.readouterr().err


def test_the_callers_python_path_does_not_reach_the_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "oo_ratchet").mkdir()
    (tmp_path / "oo_ratchet" / "__init__.py").write_text(
        "raise SystemExit(9)\n", encoding="utf-8"
    )
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    assert main([_INSTALLED, __version__]) == 0


def test_an_install_that_deposits_a_blank_guide_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = (
        "import os, pathlib, sys\n"
        "if sys.argv[1] == 'enable':\n"
        "    guide = pathlib.Path('.punt-labs/local/oo-ratchet/CLAUDE.md')\n"
        "    guide.parent.mkdir(parents=True)\n"
        "    guide.write_text('\\n')\n"
        "    raise SystemExit(0)\n"
        f"os.execv({_INSTALLED!r}, [{_INSTALLED!r}, *sys.argv[1:]])"
    )
    assert main([_fake(tmp_path, body), __version__]) == 1
    assert "guide" in capsys.readouterr().err
