"""`oo-ratchet doctor` end to end: the report, the exit code and the JSON form."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main as run
from oo_ratchet.commands import COMMANDS
from oo_ratchet.doctor.cli import main
from oo_ratchet.gates import GATES


def test_doctor_is_a_command() -> None:
    assert COMMANDS["doctor"] is main


def test_every_gate_is_still_a_command_and_doctor_is_not_a_gate() -> None:
    assert all(COMMANDS[name] is gate for name, gate in GATES.items())
    assert "doctor" not in GATES


def test_a_healthy_machine_reports_ok_and_exits_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "  ok    python" in out
    assert "FAIL" not in out


def test_a_failed_check_exits_one_and_says_which(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert main([]) == 1
    assert "  FAIL  git" in capsys.readouterr().out


def test_json_prints_one_object_with_the_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    assert {c["name"] for c in data["checks"]} >= {"python", "oo-ratchet", "git"}


def test_help_prints_usage_and_exits_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["--help"])
    assert stop.value.code == 0
    assert "oo-ratchet doctor" in capsys.readouterr().out


def test_an_unknown_flag_exits_two() -> None:
    with pytest.raises(SystemExit) as stop:
        main(["--bogus"])
    assert stop.value.code == 2


def test_the_command_line_entry_point_runs_doctor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run(["doctor"]) == 0
    assert "  ok    python" in capsys.readouterr().out
