"""`oo-ratchet install` and `uninstall` through the CLI, with stub programs on PATH."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _stubs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listing: str) -> Path:
    """Put logging ``claude`` and ``ssh`` stubs first on PATH; return the log."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    log.write_text("")
    claude = bin_dir / "claude"
    claude.write_text(
        "#!/bin/sh\n"
        f'echo "claude $* stdin=$(cat | wc -c | tr -d \' \')" >> "{log}"\n'
        f'case "$*" in\n  "plugin list") printf \'{listing}\' ;;\nesac\n'
    )
    ssh = bin_dir / "ssh"
    ssh.write_text(f'#!/bin/sh\necho "ssh $*" >> "{log}"\nexit 255\n')
    for stub in (claude, ssh):
        stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    monkeypatch.delenv("OO_RATCHET_NO_PLUGIN", raising=False)
    return log


def test_install_no_plugin_prints_one_json_object_and_runs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, "")
    assert main(["install", "--no-plugin", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True
    assert report["plugin"] == "skipped"
    assert "CLI installed" in report["message"]
    assert log.read_text() == ""


def test_install_honours_the_environment_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, "")
    monkeypatch.setenv("OO_RATCHET_NO_PLUGIN", "1")
    assert main(["install"]) == 0
    assert "plugin skipped (OO_RATCHET_NO_PLUGIN=1)" in capsys.readouterr().out
    assert log.read_text() == ""


def test_install_runs_claude_with_no_stdin_and_verifies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, "oo-ratchet@punt-labs\\n")
    assert main(["install", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["plugin"] == "installed"
    calls = log.read_text().splitlines()
    assert "claude plugin install oo-ratchet@punt-labs --scope user stdin=0" in calls
    assert all(c.endswith("stdin=0") for c in calls if c.startswith("claude"))


def test_install_fails_with_exit_one_when_the_plugin_is_not_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stubs(tmp_path, monkeypatch, "")
    assert main(["install", "--json"]) == 1
    assert "not listed" in json.loads(capsys.readouterr().out)["error"]


def test_uninstall_of_an_absent_plugin_exits_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, "")
    assert main(["uninstall"]) == 0
    out = capsys.readouterr().out
    assert "not installed" in out
    assert "uv tool uninstall punt-oo-ratchet" in out
    assert "uninstall" not in log.read_text()
