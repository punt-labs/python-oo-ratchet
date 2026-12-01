"""The ratchet actions fail closed on a scan that missed part of the package.

``--check`` and ``--update`` used to look only at the files the diff touched:
an unparseable module elsewhere passed, and an unreadable touched module read
as "failed to parse". Both are incomplete scans now: exit 2, naming the file.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.incomplete_scan.scan_cli import CLEAN, commit, run

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

GOOD = CLEAN + "\n\ndef one() -> int:\n    return 1\n"
BROKEN = "def broken(:\n"
GATES = ["oo", "coupling"]


def _adopted(git_sandbox: GitSandbox, capsys: pytest.CaptureFixture[str]) -> Path:
    """Commit a clean package with both gates' baselines; return the root."""
    root = commit(git_sandbox, {"pkg/__init__.py": CLEAN, "pkg/a.py": GOOD})
    for gate in GATES:
        code, out = run(capsys, gate, "pkg", "--update")
        assert code == 0, out
    git_sandbox.commit("baselines")
    return root


@pytest.mark.parametrize("gate", GATES)
def test_check_exits_2_on_an_untouched_unparseable_module(
    gate: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    _adopted(git_sandbox, capsys)
    git_sandbox.write("pkg/b.py", BROKEN)
    git_sandbox.commit("broken module")
    code, out = run(capsys, gate, "pkg", "--check", "--base-ref", "HEAD")
    assert code == 2, out
    assert "incomplete scan: pkg/b.py could not be parsed" in out


@pytest.mark.parametrize("gate", GATES)
def test_check_exits_2_on_a_touched_unparseable_module(
    gate: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    _adopted(git_sandbox, capsys)
    git_sandbox.write("pkg/a.py", BROKEN)
    code, out = run(capsys, gate, "pkg", "--check", "--base-ref", "HEAD")
    assert code == 2, out
    assert "incomplete scan: pkg/a.py could not be parsed" in out


@pytest.mark.parametrize("gate", GATES)
def test_update_exits_2_on_an_unparseable_module_and_writes_nothing(
    gate: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    root = _adopted(git_sandbox, capsys)
    git_sandbox.write("pkg/b.py", BROKEN)
    git_sandbox.write("pkg/a.py", GOOD + "\n\ndef _two() -> int:\n    return 2\n")
    state = root / ".punt-labs" / "oo-ratchet"
    before = {p.name: p.read_text() for p in state.iterdir()}
    code, out = run(capsys, gate, "pkg", "--update", "--base-ref", "HEAD")
    assert code == 2, out
    assert "incomplete scan: pkg/b.py could not be parsed" in out
    assert {p.name: p.read_text() for p in state.iterdir()} == before


@pytest.fixture
def locked_module(git_sandbox: GitSandbox) -> Iterator[Path]:
    """Return ``pkg/a.py`` of an adopted package, changed and made unreadable."""
    import os

    if os.geteuid() == 0:
        pytest.skip("root reads a mode-000 file")
    path = git_sandbox.root / "pkg" / "a.py"
    yield path
    path.chmod(0o644)


@pytest.mark.parametrize("gate", GATES)
def test_check_exits_2_on_an_unreadable_touched_module(
    gate: str,
    git_sandbox: GitSandbox,
    locked_module: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    _adopted(git_sandbox, capsys)
    locked_module.write_text(GOOD + "\n\ndef _two() -> int:\n    return 2\n")
    locked_module.chmod(0)
    code, out = run(capsys, gate, "pkg", "--check", "--base-ref", "HEAD")
    assert code == 2, out
    assert "incomplete scan: cannot read pkg/a.py: Permission denied" in out
    assert "failed to parse" not in out


def test_coupling_exits_2_on_an_unreadable_package_init(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import os

    if os.geteuid() == 0:
        pytest.skip("root reads a mode-000 file")
    root = commit(
        git_sandbox,
        {"pkg/__init__.py": CLEAN, "pkg/sub/__init__.py": CLEAN, "pkg/sub/m.py": GOOD},
    )
    init = root / "pkg" / "sub" / "__init__.py"
    init.chmod(0)
    monkeypatch.chdir(root)
    try:
        code, out = run(capsys, "coupling", "pkg", "--json")
    finally:
        init.chmod(0o644)
    assert code == 2, out
    assert "incomplete scan: cannot read pkg/sub/__init__.py" in out
