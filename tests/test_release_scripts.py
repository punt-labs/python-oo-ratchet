"""`punt release` needs the two plugin scripts a project with a plugin carries."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
NAMES = ("release-plugin.sh", "restore-dev-plugin.sh")


@pytest.mark.parametrize("name", NAMES)
def test_the_plugin_release_script_exists_and_is_executable(name: str) -> None:
    script = SCRIPTS / name
    assert script.is_file()
    assert os.access(script, os.X_OK)


@pytest.mark.parametrize("name", NAMES)
def test_the_plugin_release_script_succeeds_with_nothing_to_swap(name: str) -> None:
    done = subprocess.run(
        ["bash", str(SCRIPTS / name)], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0
    assert "nothing to" in done.stdout
