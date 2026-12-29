"""`oo-ratchet install` and `uninstall` through the CLI, with stub programs on PATH."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

USER = '[{"id": "oo-ratchet@punt-labs", "scope": "user", "enabled": true}]'


def _stubs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listing: str) -> Path:
    """Put logging ``claude`` and ``ssh`` stubs first on PATH; return the log."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    log.write_text("")
    claude = bin_dir / "claude"
    claude.write_text(
        "#!/bin/sh\n"
        f"echo \"claude $* stdin=$(cat | wc -c | tr -d ' ')"
        f' gitconfig=$GIT_CONFIG_COUNT,$GIT_CONFIG_KEY_0,$GIT_CONFIG_VALUE_0"'
        f' >> "{log}"\n'
        f"case \"$*\" in\n  \"plugin list --json\") printf '%s' '{listing}' ;;\n"
        "  \"plugin marketplace list --json\") printf '[]' ;;\nesac\n"
    )
    ssh = bin_dir / "ssh"
    ssh.write_text(f'#!/bin/sh\necho "ssh $*" >> "{log}"\nexit 255\n')
    for stub in (claude, ssh):
        stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    for name in (
        "OO_RATCHET_NO_PLUGIN",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_KEY_0",
        "GIT_CONFIG_VALUE_0",
    ):
        monkeypatch.delenv(name, raising=False)
    return log


def test_install_no_plugin_prints_one_json_object_and_runs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, "[]")
    assert main(["install", "--no-plugin", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True
    assert report["plugin"] == "skipped"
    assert "CLI installed" in report["message"]
    assert "Add it later with: oo-ratchet install" in report["message"]
    assert "claude plugin" not in report["message"]
    assert log.read_text() == ""


def test_install_honours_the_environment_switch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, "[]")
    monkeypatch.setenv("OO_RATCHET_NO_PLUGIN", "1")
    assert main(["install"]) == 0
    assert "plugin skipped (OO_RATCHET_NO_PLUGIN=1)" in capsys.readouterr().out
    assert log.read_text() == ""


def test_install_warns_on_stderr_when_the_switch_is_not_exactly_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, USER)
    monkeypatch.setenv("OO_RATCHET_NO_PLUGIN", "true")
    assert main(["install", "--json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["plugin"] == "installed"
    assert "OO_RATCHET_NO_PLUGIN is 'true'" in captured.err
    assert "only 1 skips the plugin" in captured.err
    assert "claude plugin install oo-ratchet@punt-labs" in log.read_text()


def test_install_runs_claude_with_no_stdin_and_verifies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, USER)
    assert main(["install", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["plugin"] == "installed"
    calls = log.read_text().splitlines()
    assert (
        "claude plugin install oo-ratchet@punt-labs --scope user stdin=0 gitconfig=,,"
        in calls
    )
    assert all(" stdin=0 " in c for c in calls)


def test_install_adds_the_https_url_and_leaves_gits_environment_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """No ``insteadOf`` entry is added to what ``claude`` inherits, and no probe."""
    log = _stubs(tmp_path, monkeypatch, USER)
    assert main(["install", "--json"]) == 0
    assert capsys.readouterr().err == ""
    calls = log.read_text().splitlines()
    assert (
        "claude plugin marketplace add "
        "https://github.com/punt-labs/claude-plugins.git stdin=0 gitconfig=,,"
    ) in calls
    assert all(c.startswith("claude ") for c in calls), calls
    assert not any("insteadOf" in c for c in calls), calls


def test_the_callers_git_configuration_reaches_claude_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = _stubs(tmp_path, monkeypatch, USER)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "safe.directory")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "*")
    assert main(["install", "--json"]) == 0
    calls = log.read_text().splitlines()
    assert calls
    assert all(c.endswith(" gitconfig=1,safe.directory,*") for c in calls), calls


def test_install_fails_with_exit_one_when_the_plugin_is_not_listed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stubs(tmp_path, monkeypatch, "[]")
    assert main(["install", "--json"]) == 1
    captured = capsys.readouterr()
    assert "not listed" in json.loads(captured.out)["error"]
    assert "oo-ratchet install: error:" in captured.err
    assert "not listed" in captured.err


def test_undecodable_claude_output_is_a_json_error_not_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, "[]")
    claude = tmp_path / "bin" / "claude"
    claude.write_text(
        "#!/bin/sh\n"
        f'echo "claude $*" >> "{log}"\n'
        'case "$*" in\n  "plugin list --json") printf \'\\377\\376\' ;;\n'
        "  \"plugin marketplace list --json\") printf '[]' ;;\nesac\n"
    )
    assert main(["install", "--json"]) == 1
    captured = capsys.readouterr()
    assert "printed no JSON" in json.loads(captured.out)["error"]
    assert "oo-ratchet install: error:" in captured.err


def test_a_failed_uninstall_under_json_reports_on_both_streams(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stubs(tmp_path, monkeypatch, "not json")
    assert main(["uninstall", "--json"]) == 1
    captured = capsys.readouterr()
    assert "JSON" in json.loads(captured.out)["error"]
    assert "oo-ratchet uninstall: error:" in captured.err


def test_uninstall_under_json_prints_one_success_object(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _stubs(tmp_path, monkeypatch, "[]")
    assert main(["uninstall", "--json"]) == 0
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["ok"] is True
    assert set(report) == {"ok", "plugin", "message"}
    assert "not installed" in report["message"]
    assert captured.err == ""


def test_uninstall_of_an_absent_plugin_exits_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, "[]")
    assert main(["uninstall"]) == 0
    out = capsys.readouterr().out
    assert "not installed" in out
    assert "uv tool uninstall punt-oo-ratchet" in out
    assert "uninstall" not in log.read_text()


def test_uninstall_of_the_last_punt_labs_plugin_removes_the_marketplace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = _stubs(tmp_path, monkeypatch, USER)
    gone = tmp_path / "gone"
    market = json.dumps(
        [{"name": "punt-labs", "source": "github", "repo": "punt-labs/claude-plugins"}]
    )
    (tmp_path / "bin" / "claude").write_text(
        "#!/bin/sh\n"
        f'echo "claude $*" >> "{log}"\n'
        'case "$*" in\n'
        f'  "plugin uninstall oo-ratchet@punt-labs --scope user") : > "{gone}" ;;\n'
        f'  "plugin list --json") if [ -e "{gone}" ]; then printf "[]";'
        f" else printf '%s' '{USER}'; fi ;;\n"
        f"  \"plugin marketplace list --json\") printf '%s' '{market}' ;;\n"
        "esac\n"
    )
    assert main(["uninstall"]) == 0
    out = capsys.readouterr().out
    assert "marketplace punt-labs removed" in out
    assert log.read_text().splitlines()[-1] == (
        "claude plugin marketplace remove punt-labs"
    )
