"""A directory the scan cannot list fails the gate instead of shrinking it."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from tests.incomplete_scan.scan_cli import CLEAN, commit, run

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

HIDDEN = "class Bad:\n    def __init__(self, a, b, c, d, e):\n        self.a = a\n"
LAYERS = (
    '[project]\nname = "pkg"\n\n'
    '[tool.oo-ratchet.layers.core]\nprefixes = ["locked"]\nimports = []\n'
)


@pytest.fixture
def locked_dir(git_sandbox: GitSandbox) -> Iterator[Path]:
    """Return ``pkg/locked`` of a committed package, made unreadable."""
    if os.geteuid() == 0:
        pytest.skip("root lists a mode-000 directory")
    root = commit(
        git_sandbox,
        {
            "pyproject.toml": LAYERS,
            "pkg/__init__.py": CLEAN,
            "pkg/locked/__init__.py": CLEAN,
            "pkg/locked/hidden.py": HIDDEN,
        },
    )
    locked = root / "pkg" / "locked"
    locked.chmod(0)
    yield locked
    locked.chmod(0o755)


@pytest.mark.parametrize(
    "argv",
    [
        ("coupling", "pkg", "--threshold"),
        ("coupling", "pkg", "--json"),
        ("oo", "pkg", "--threshold"),
        ("oo", "pkg", "--check"),
        ("suppressions", "pkg", "--json"),
        ("design", "pkg", "--json"),
        ("layers", "pkg", "--json"),
    ],
)
def test_gate_exits_2_naming_the_directory(
    argv: tuple[str, ...],
    locked_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(locked_dir.parents[1])
    code, out = run(capsys, *argv)
    assert code == 2, out
    # design prints its own "oo-ratchet design: <cause>"; the rest go through
    # the dispatcher's "incomplete scan: <cause>".
    assert "cannot read pkg/locked: Permission denied" in out


def test_namespace_scan_exits_2(
    locked_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(locked_dir.parents[1])
    code, out = run(capsys, "oo", "pkg", "--namespace", "pkg", "--threshold")
    assert code == 2, out
    assert "incomplete scan: cannot read" in out
