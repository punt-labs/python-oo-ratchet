"""The plugin layout tests must pass on the tree the release PR carries.

`punt release` runs `scripts/release-plugin.sh`, which renames the plugin and
removes every `-dev` command, and CI then runs the suite on that commit. This
runs the real script on a copy of the tracked files and the layout tests there.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST = Path("plugin") / ".claude-plugin" / "plugin.json"
LAYOUT = "tests/plugin/test_layout.py"
ONLY_SKIP = "the tagged release commit carries no -dev twins"


def _plugin_name(manifest: str) -> str:
    return str(json.loads(manifest)["name"])


def _output(cwd: Path, *argv: str, env: dict[str, str] | None = None) -> str:
    """Run `argv` in `cwd`; a failure shows everything the command printed."""
    done = subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=300,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


def _copy_tracked(target: Path) -> None:
    deleted = set(_output(ROOT, "git", "ls-files", "-z", "--deleted").split("\0"))
    for name in _output(ROOT, "git", "ls-files", "-z").split("\0"):
        if not name or name in deleted:
            continue
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, destination)


def _inner_environment(tree: Path) -> dict[str, str]:
    """The caller's environment without options that narrow or recolor the run."""
    kept = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("PYTEST_") and k not in ("FORCE_COLOR", "PY_COLORS")
    }
    return {**kept, "PYTHONPATH": str(tree / "src")}


@pytest.mark.skipif(
    not _plugin_name((ROOT / MANIFEST).read_text("utf-8")).endswith("-dev"),
    reason="already the released tree: nothing to swap",
)
def test_the_layout_tests_pass_after_the_release_swap(tmp_path: Path) -> None:
    tree = tmp_path / "released"
    tree.mkdir()
    _copy_tracked(tree)
    GitSandbox(tree).commit("dev state")

    _output(tree, "bash", "scripts/release-plugin.sh")

    committed = _output(tree, "git", "show", f"HEAD:{MANIFEST.as_posix()}")
    assert not _plugin_name(committed).endswith("-dev")
    assert _output(tree, "git", "status", "--porcelain", "--untracked-files=no") == ""
    assert not list((tree / "plugin" / "commands").glob("*-dev.md"))
    assert (tree / "src" / "oo_ratchet" / "gates.py").is_file()
    report = _output(
        tree,
        sys.executable,
        "-m",
        "pytest",
        LAYOUT,
        "-q",
        "-rs",
        "-p",
        "no:cacheprovider",
        env=_inner_environment(tree),
    )
    skips = [line for line in report.splitlines() if line.startswith("SKIPPED")]
    assert skips
    assert all(line.endswith(ONLY_SKIP) for line in skips), report
