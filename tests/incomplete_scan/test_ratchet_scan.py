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
LAYERS = (
    '[project]\nname = "pkg"\n\n'
    '[tool.oo-ratchet.layers.core]\nprefixes = ["a"]\nimports = []\n'
)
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


def test_audit_completeness_exits_2_on_an_unbaselined_unparseable_module(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = commit(git_sandbox, {"pkg/__init__.py": CLEAN, "pkg/a.py": GOOD})
    monkeypatch.chdir(root)
    assert run(capsys, "oo", "pkg", "--update")[0] == 0
    git_sandbox.write("pkg/b.py", BROKEN)
    code, out = run(capsys, "oo", "pkg", "--audit-completeness")
    assert code == 2, out
    assert "incomplete scan: pkg/b.py could not be parsed" in out


@pytest.fixture
def unlistable_parent(git_sandbox: GitSandbox) -> Iterator[Path]:
    """Return a repository whose ``outer`` (holding ``outer/pkg``) is mode 600.

    ``stat`` of ``outer/pkg`` then fails with EACCES: the gate cannot tell
    whether its source is there, which is not the same as "not found".
    """
    import os

    if os.geteuid() == 0:
        pytest.skip("root stats through a mode-600 directory")
    root = commit(
        git_sandbox,
        {
            "pyproject.toml": LAYERS,
            "outer/pkg/__init__.py": CLEAN,
            "outer/pkg/a.py": GOOD,
        },
    )
    outer = root / "outer"
    outer.chmod(0o600)
    yield root
    outer.chmod(0o755)


@pytest.mark.parametrize(
    "argv",
    [
        ("oo", "outer/pkg", "--threshold"),
        ("coupling", "outer/pkg", "--threshold"),
        ("layers", "outer/pkg", "--json"),
        ("suppressions", "outer/pkg", "--json"),
        ("goal", "show", "outer/pkg"),
        ("goal", "propose", "outer/pkg", "--dry-run-prompt"),
    ],
)
def test_source_under_an_unlistable_parent_exits_2(
    argv: tuple[str, ...],
    unlistable_parent: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(unlistable_parent)
    code, out = run(capsys, *argv)
    assert code == 2, out
    assert "Not found" not in out
    assert "cannot tell whether outer/pkg exists: Permission denied" in out


def test_repository_lookup_under_an_unlistable_parent_raises(
    unlistable_parent: Path,
) -> None:
    from oo_ratchet.core.adapters.gitrepo import GitRepo
    from oo_ratchet.core.domain.errors import IncompleteScanError

    with pytest.raises(
        IncompleteScanError, match=r"cannot tell whether .*: Permission denied"
    ):
        GitRepo.stateless(unlistable_parent / "outer" / "pkg")
