"""A package scanned as ``.`` from inside reports what its parent run does."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from tests.incomplete_scan.scan_cli import CLEAN, commit, run

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

CYCLE = {
    "pkg/__init__.py": CLEAN,
    "pkg/a.py": CLEAN
    + "from pkg.b import beta\n\n\ndef alpha() -> int:\n    return beta()\n",
    "pkg/b.py": CLEAN
    + "from pkg.a import alpha\n\n\ndef beta() -> int:\n    return alpha()\n",
}


def test_cycle_count_does_not_depend_on_cwd(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = commit(git_sandbox, CYCLE)
    monkeypatch.chdir(root)
    _, outside = run(capsys, "coupling", "show", "pkg", "--json")
    monkeypatch.chdir(root / "pkg")
    _, inside = run(capsys, "coupling", "show", ".", "--json")
    from_parent = json.loads(outside)
    from_inside = json.loads(inside)
    assert from_parent["aggregate"]["circular_imports"] == 1
    assert from_inside == from_parent


@pytest.mark.parametrize("spelling", [".", "../pkg", "./"])
def test_check_fails_on_the_cycle_from_inside(
    spelling: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(commit(git_sandbox, CYCLE) / "pkg")
    code, out = run(capsys, "coupling", "show", spelling)
    assert code == 1, out
    assert "circular_imports                 1.00 == 0        FAIL *" in out
