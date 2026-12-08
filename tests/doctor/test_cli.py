"""`oo-ratchet doctor` end to end: the report, the exit code and the JSON form."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import typer

from oo_ratchet.__main__ import app, main
from oo_ratchet.commands import COMMANDS
from oo_ratchet.gates import GATES

if TYPE_CHECKING:
    import pytest


def _top_level_commands() -> set[str]:
    """Return the names of the commands and nouns directly under ``oo-ratchet``."""
    return set(typer.main.get_group(app).commands)


def test_doctor_is_a_command() -> None:
    assert "doctor" in COMMANDS
    assert "doctor" in _top_level_commands()


def test_every_gate_is_still_a_command_and_doctor_is_not_a_gate() -> None:
    assert set(GATES) <= set(COMMANDS)
    assert set(GATES) <= _top_level_commands()
    assert "doctor" not in GATES


def test_every_command_but_version_records_usage() -> None:
    """A noun added to the app and not to ``COMMANDS`` would record no usage event.

    ``version`` is the one command that never records usage.
    """
    assert _top_level_commands() - {"version"} == set(COMMANDS)


def test_a_healthy_machine_reports_ok_and_exits_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["doctor"]) == 0
    out = capsys.readouterr().out
    assert "  ok    python" in out
    assert "FAIL" not in out


def test_a_failed_check_exits_one_and_says_which(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert main(["doctor"]) == 1
    assert "  FAIL  git" in capsys.readouterr().out


def test_json_prints_one_object_with_the_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["doctor", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    assert {c["name"] for c in data["checks"]} >= {"python", "oo-ratchet", "git"}


def test_help_prints_usage_and_exits_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["doctor", "--help"]) == 0
    assert "oo-ratchet doctor" in capsys.readouterr().out


def test_an_unknown_flag_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["doctor", "--bogus"]) == 2
    assert "No such option: --bogus" in capsys.readouterr().err


def test_the_command_line_entry_point_runs_doctor(tmp_path: Path) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "oo_ratchet", "doctor"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "  ok    python" in done.stdout
