"""`install.sh` installs the CLI, runs `oo-ratchet install` and runs `doctor`.

Each test runs the real script in a scratch HOME with stub `uv`, `claude`, `ssh`
and `oo-ratchet` commands that log their arguments, so nothing real is installed
and no real git configuration is read or written.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.programs import program

ROOT = Path(__file__).resolve().parent.parent.parent
INSTALL = ROOT / "install.sh"
_USER_LISTING = '[{"id": "oo-ratchet@punt-labs", "scope": "user", "enabled": true}]'


@dataclass(frozen=True)
class Run:
    """The result of one run of the script and what the stubs logged."""

    done: subprocess.CompletedProcess[str]
    calls: list[str]


def _stub(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def _run(
    tmp_path: Path,
    *args: str,
    uv_install_ok: bool = True,
    doctor_rc: int = 0,
    install_rc: int = 0,
    programs: tuple[str, ...] = ("claude", "git"),
    extra: dict[str, str] | None = None,
    real_install: bool = False,
) -> Run:
    """Run the script; ``real_install`` makes ``oo-ratchet install`` the real CLI."""
    home = tmp_path / "home"
    bin_dir = tmp_path / "bin"
    tool_bin = tmp_path / "toolbin"
    for directory in (home, bin_dir, tool_bin):
        directory.mkdir(parents=True)
    log = tmp_path / "calls.log"
    log.write_text("")
    install = "exit 0" if uv_install_ok else "exit 1"
    _stub(
        bin_dir / "uv",
        f'echo "uv $*" >> "{log}"\n'
        f'case "$1 $2" in\n'
        f'  "tool install") {install} ;;\n'
        f'  "tool dir") echo "{tool_bin}" ;;\n'
        f"esac",
    )
    if "claude" in programs:
        _stub(
            bin_dir / "claude",
            f'echo "claude $*" >> "{log}"\n'
            'case "$*" in\n'
            '  "plugin list") echo "oo-ratchet@punt-labs" ;;\n'
            f"  \"plugin list --json\") printf '%s' '{_USER_LISTING}' ;;\n"
            "  \"plugin marketplace list --json\") printf '[]' ;;\n"
            "esac",
        )
    if "git" in programs:
        _stub(bin_dir / "git", f'echo "git $*" >> "{log}"')
    _stub(bin_dir / "ssh", f'echo "ssh $*" >> "{log}"\nexit 1')
    _stub(
        bin_dir / "python3",
        'case "$2" in\n  *major*) echo 3 ;;\n  *minor*) echo 13 ;;\nesac',
    )
    install_step = (
        f'exec "{sys.executable}" -m oo_ratchet "$@"'
        if real_install
        else f"exit {install_rc}"
    )
    _stub(
        tool_bin / "oo-ratchet",
        f'echo "oo-ratchet $*" >> "{log}"\n'
        f'case "$1" in\n  install) {install_step} ;;\n'
        f"  doctor) exit {doctor_rc} ;;\nesac",
    )
    # No system directory is on PATH, so a program is present only when stubbed:
    # the script and the stubs use shell builtins alone.
    path = f"{bin_dir}:{tool_bin}"
    environment = {
        "HOME": str(home),
        "PATH": path,
        "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        **(extra or {}),
    }
    done = subprocess.run(
        [program("sh"), str(INSTALL), *args],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        stdin=subprocess.DEVNULL,
    )
    return Run(done, log.read_text().splitlines())


def _pinned_version() -> str:
    match = re.search(r'^VERSION="([^"]+)"$', INSTALL.read_text(), re.MULTILINE)
    assert match, 'install.sh needs a literal VERSION="x.y.z" line'
    return match.group(1)


def test_the_script_is_posix_shell_that_parses() -> None:
    assert (
        subprocess.run([program("sh"), "-n", str(INSTALL)], check=False).returncode == 0
    )


def test_the_script_is_executable() -> None:
    assert os.access(INSTALL, os.X_OK)


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck not found")
def test_shellcheck_passes() -> None:
    done = subprocess.run(
        [program("shellcheck"), str(INSTALL)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout


def test_the_pinned_version_names_a_release_of_this_package() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", _pinned_version())


def test_it_installs_the_pinned_cli_then_runs_install_then_doctor(
    tmp_path: Path,
) -> None:
    run = _run(tmp_path)
    assert run.done.returncode == 0, run.done.stderr
    version = _pinned_version()
    expected = [
        f"uv tool install --force --no-build punt-oo-ratchet=={version}",
        "uv tool dir --bin",
        "oo-ratchet install",
        "oo-ratchet doctor",
    ]
    positions = [
        next(i for i, call in enumerate(run.calls) if call == want) for want in expected
    ]
    assert positions == sorted(positions)


def test_a_failed_doctor_fails_the_install_and_says_so_last(tmp_path: Path) -> None:
    run = _run(tmp_path, doctor_rc=1)
    assert run.done.returncode == 1
    assert "doctor reported issues" in run.done.stdout
    assert "is ready!" not in run.done.stdout
    assert run.done.stderr.strip().splitlines()[-1] == (
        "install.sh: failed: oo-ratchet doctor reported issues"
    )


def test_a_healthy_doctor_says_the_tool_is_ready(tmp_path: Path) -> None:
    run = _run(tmp_path)
    assert run.done.returncode == 0, run.done.stderr
    assert "is ready" in run.done.stdout


def test_a_failed_cli_install_stops_the_script(tmp_path: Path) -> None:
    run = _run(tmp_path, uv_install_ok=False)
    assert run.done.returncode != 0
    assert "Failed to install" in run.done.stdout + run.done.stderr
    assert not any(call.startswith("claude plugin install") for call in run.calls)


def test_the_script_runs_no_plugin_command_itself(tmp_path: Path) -> None:
    """`oo-ratchet install` owns the plugin steps, the SSH probe included."""
    calls = _run(tmp_path).calls
    assert not any(c.startswith(("claude ", "ssh ", "git ")) for c in calls)


def _skipped(run: Run) -> None:
    """Assert the run installed the CLI only and said how to add the plugin."""
    assert run.done.returncode == 0, run.done.stderr
    assert "oo-ratchet install --no-plugin" in run.calls
    assert "oo-ratchet doctor" in run.calls
    assert "CLI installed and working; plugin skipped" in run.done.stdout
    assert "oo-ratchet install" in run.done.stdout.split("plugin skipped", 1)[1]
    assert "restart" not in run.done.stdout.lower()
    assert "is ready!" not in run.done.stdout


def test_no_plugin_flag_is_passed_to_the_install_command(tmp_path: Path) -> None:
    _skipped(_run(tmp_path, "--no-plugin"))


def test_a_missing_claude_skips_the_plugin_in_the_script(tmp_path: Path) -> None:
    _skipped(_run(tmp_path, programs=("git",)))


def test_a_missing_git_skips_the_plugin_in_the_script(tmp_path: Path) -> None:
    _skipped(_run(tmp_path, programs=("claude",)))


def test_the_environment_switch_is_exactly_one(tmp_path: Path) -> None:
    _skipped(_run(tmp_path / "one", extra={"OO_RATCHET_NO_PLUGIN": "1"}))
    other = _run(tmp_path / "yes", extra={"OO_RATCHET_NO_PLUGIN": "yes"})
    assert "oo-ratchet install" in other.calls
    assert "oo-ratchet install --no-plugin" not in other.calls


def test_a_switch_that_is_not_one_is_named_in_the_installer_output(
    tmp_path: Path,
) -> None:
    """The real ``oo-ratchet install`` runs, so its warning reaches the user."""
    run = _run(tmp_path, extra={"OO_RATCHET_NO_PLUGIN": "yes"}, real_install=True)
    assert run.done.returncode == 0, run.done.stderr
    assert "oo-ratchet install" in run.calls
    assert "claude plugin install oo-ratchet@punt-labs --scope user" in run.calls
    assert "OO_RATCHET_NO_PLUGIN is 'yes'" in run.done.stderr
    assert "only 1 skips the plugin" in run.done.stderr


def test_help_prints_usage_and_installs_nothing(tmp_path: Path) -> None:
    for flag in ("-h", "--help"):
        run = _run(tmp_path / flag.strip("-"), flag)
        assert run.done.returncode == 0
        assert "--no-plugin" in run.done.stdout
        assert run.calls == []


def test_an_unknown_option_exits_two_before_any_work(tmp_path: Path) -> None:
    run = _run(tmp_path, "--bogus")
    assert run.done.returncode == 2
    assert "install.sh: unknown option: --bogus" in run.done.stderr
    assert "Usage:" in run.done.stderr
    assert run.calls == []


def test_a_failed_plugin_setup_fails_the_install_after_doctor_runs(
    tmp_path: Path,
) -> None:
    run = _run(tmp_path, install_rc=1)
    assert run.done.returncode == 1
    assert "oo-ratchet doctor" in run.calls
    assert "is ready!" not in run.done.stdout
    assert run.done.stderr.strip().splitlines()[-1] == (
        "install.sh: failed: the Claude Code plugin did not install (see above);"
        " retry with: oo-ratchet install"
    )


def test_a_failed_cli_only_install_fails_the_script_after_doctor_runs(
    tmp_path: Path,
) -> None:
    run = _run(tmp_path, "--no-plugin", install_rc=1)
    assert run.done.returncode == 1
    assert "oo-ratchet install --no-plugin" in run.calls
    assert "oo-ratchet doctor" in run.calls
    assert "CLI installed and working" not in run.done.stdout
    assert run.done.stderr.strip().splitlines()[-1] == (
        "install.sh: failed: 'oo-ratchet install --no-plugin' failed (see above)"
    )


def test_a_failed_plugin_and_doctor_name_both_in_the_last_line(tmp_path: Path) -> None:
    run = _run(tmp_path, install_rc=1, doctor_rc=1)
    assert run.done.returncode == 1
    last = run.done.stderr.strip().splitlines()[-1]
    assert "plugin did not install" in last
    assert "doctor reported issues" in last


def test_the_https_fallback_for_ssh_is_removed_when_the_script_ends(
    tmp_path: Path,
) -> None:
    _run(tmp_path)
    config = tmp_path / "home" / ".gitconfig"
    assert "insteadOf" not in (config.read_text() if config.exists() else "")
