"""`install.sh` installs the CLI, registers the plugin and runs `doctor`.

Each test runs the real script in a scratch HOME with stub `uv`, `claude`, `ssh`
and `oo-ratchet` commands that log their arguments, so nothing real is installed
and no real git configuration is read or written.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.programs import program

ROOT = Path(__file__).resolve().parent.parent.parent
INSTALL = ROOT / "install.sh"


@dataclass(frozen=True)
class Run:
    """The result of one run of the script and what the stubs logged."""

    done: subprocess.CompletedProcess[str]
    calls: list[str]


def _stub(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def _run(tmp_path: Path, *, uv_install_ok: bool = True, doctor_rc: int = 0) -> Run:
    home = tmp_path / "home"
    bin_dir = tmp_path / "bin"
    tool_bin = tmp_path / "toolbin"
    for directory in (home, bin_dir, tool_bin):
        directory.mkdir()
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
    _stub(
        bin_dir / "claude",
        f'echo "claude $*" >> "{log}"\n'
        'case "$*" in\n'
        '  "plugin list") echo "oo-ratchet@punt-labs" ;;\n'
        "esac",
    )
    _stub(bin_dir / "ssh", f'echo "ssh $*" >> "{log}"\nexit 1')
    _stub(
        bin_dir / "python3",
        'case "$2" in\n  *major*) echo 3 ;;\n  *minor*) echo 13 ;;\nesac',
    )
    _stub(tool_bin / "oo-ratchet", f'echo "oo-ratchet $*" >> "{log}"\nexit {doctor_rc}')
    path = f"{bin_dir}:{tool_bin}:/usr/bin:/bin"
    environment = {
        "HOME": str(home),
        "PATH": path,
        "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    done = subprocess.run(
        [program("sh", environment), str(INSTALL)],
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


def test_it_installs_the_pinned_cli_then_the_plugin_then_runs_doctor(
    tmp_path: Path,
) -> None:
    run = _run(tmp_path)
    assert run.done.returncode == 0, run.done.stderr
    version = _pinned_version()
    expected = [
        f"uv tool install --force punt-oo-ratchet=={version}",
        "uv tool dir --bin",
        "claude plugin marketplace add punt-labs/claude-plugins",
        "claude plugin install oo-ratchet@punt-labs --scope user",
        "oo-ratchet doctor",
    ]
    positions = [
        next(i for i, call in enumerate(run.calls) if call == want) for want in expected
    ]
    assert positions == sorted(positions)


def test_a_failed_doctor_is_reported_but_does_not_fail_the_install(
    tmp_path: Path,
) -> None:
    run = _run(tmp_path, doctor_rc=1)
    assert run.done.returncode == 0
    assert "doctor reported issues" in run.done.stdout


def test_a_healthy_doctor_says_the_tool_is_ready(tmp_path: Path) -> None:
    assert "is ready" in _run(tmp_path).done.stdout


def test_a_failed_cli_install_stops_the_script(tmp_path: Path) -> None:
    run = _run(tmp_path, uv_install_ok=False)
    assert run.done.returncode != 0
    assert "Failed to install" in run.done.stdout + run.done.stderr
    assert not any(call.startswith("claude plugin install") for call in run.calls)


def test_the_ssh_probe_never_trusts_a_new_host_key(tmp_path: Path) -> None:
    """An installer must not write GitHub's key into known_hosts on first sight.

    With strict checking an unknown host fails the probe, and the script takes
    the HTTPS fallback instead.
    """
    probes = [c for c in _run(tmp_path).calls if c.startswith("ssh ")]
    assert probes
    for probe in probes:
        assert "StrictHostKeyChecking=yes" in probe
        assert "accept-new" not in probe


def test_the_https_fallback_for_ssh_is_removed_when_the_script_ends(
    tmp_path: Path,
) -> None:
    _run(tmp_path)
    config = tmp_path / "home" / ".gitconfig"
    assert "insteadOf" not in (config.read_text() if config.exists() else "")
