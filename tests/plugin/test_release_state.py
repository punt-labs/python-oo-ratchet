"""The plugin tests must pass on the tree the release PR carries.

`punt release` runs `scripts/release-plugin.sh`, which renames the plugin and
removes every `-dev` command, and CI then runs the suite on that commit. This
runs the real script on a copy of the tracked files and the layout tests there.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parent.parent.parent
LAYOUT = "tests/plugin/test_layout.py"
DEV_TWIN = ROOT / "plugin" / "commands" / "improve-dev.md"


def _tracked() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True
    )
    return [name for name in listed.stdout.split("\0") if name]


def _copy_tree(target: Path) -> None:
    for name in _tracked():
        source = ROOT / name
        if not source.is_file():
            continue
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


@pytest.mark.skipif(
    not DEV_TWIN.is_file(), reason="already the released tree: nothing to swap"
)
def test_the_layout_tests_pass_after_the_release_swap(tmp_path: Path) -> None:
    tree = tmp_path / "released"
    tree.mkdir()
    _copy_tree(tree)
    GitSandbox(tree).commit("dev state")
    subprocess.run(
        ["bash", "scripts/release-plugin.sh"], cwd=tree, check=True, capture_output=True
    )
    assert not (tree / "plugin" / "commands" / "improve-dev.md").exists()

    run = subprocess.run(
        [sys.executable, "-m", "pytest", LAYOUT, "-q", "-p", "no:cacheprovider"],
        cwd=tree,
        env={**os.environ, "PYTHONPATH": str(tree / "src")},
        capture_output=True,
        text=True,
        check=False,
    )

    assert run.returncode == 0, run.stdout + run.stderr
