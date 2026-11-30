"""`punt release` needs the two plugin scripts a project with a plugin carries.

The scripts succeed only when the plugin ships under its production name and has
no -dev command, since then there is nothing to swap or restore. They refuse
otherwise, so a future -dev plugin cannot pass `punt release` unnoticed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
NAMES = ("release-plugin.sh", "restore-dev-plugin.sh")


def _repo(tmp_path: Path, plugin_name: str, commands: tuple[str, ...] = ()) -> Path:
    """Build a repository holding the scripts, a plugin manifest and commands."""
    shutil.copytree(SCRIPTS, tmp_path / "scripts")
    manifest = tmp_path / "plugin" / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"name": plugin_name, "version": "0.0.0"}))
    commands_dir = tmp_path / "plugin" / "commands"
    commands_dir.mkdir()
    for command in commands:
        (commands_dir / command).write_text("---\n---\n")
    return tmp_path


def _run(repo: Path, name: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(repo / "scripts" / name)],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("name", NAMES)
def test_the_plugin_release_script_exists_and_is_executable(name: str) -> None:
    script = SCRIPTS / name
    assert script.is_file()
    assert os.access(script, os.X_OK)


@pytest.mark.parametrize("name", NAMES)
def test_the_script_succeeds_for_a_production_plugin_with_no_dev_command(
    tmp_path: Path, name: str
) -> None:
    repo = _repo(tmp_path, "oo-ratchet", ("improve.md",))
    assert _run(repo, name).returncode == 0


@pytest.mark.parametrize("name", NAMES)
def test_the_script_refuses_a_dev_named_plugin(tmp_path: Path, name: str) -> None:
    repo = _repo(tmp_path, "oo-ratchet-dev")
    done = _run(repo, name)
    assert done.returncode != 0
    assert "-dev" in done.stderr


@pytest.mark.parametrize("name", NAMES)
def test_the_script_refuses_a_dev_command(tmp_path: Path, name: str) -> None:
    repo = _repo(tmp_path, "oo-ratchet", ("improve.md", "scratch-dev.md"))
    done = _run(repo, name)
    assert done.returncode != 0
    assert "scratch-dev.md" in done.stderr
