"""A module that does not parse makes a whole-tree view exit 2, naming it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.incomplete_scan.scan_cli import CLEAN, commit, run

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

BROKEN = {"pkg/__init__.py": CLEAN, "pkg/bad.py": "def broken(:\n"}


@pytest.mark.parametrize("gate", ["coupling", "oo"])
@pytest.mark.parametrize("view", [(), ("--threshold",)])
def test_table_view_exits_2_naming_the_file(
    gate: str,
    view: tuple[str, ...],
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(commit(git_sandbox, BROKEN))
    code, out = run(capsys, gate, "pkg", *view)
    assert code == 2, out
    assert "ERROR: pkg/bad.py could not be parsed: invalid syntax" in out


@pytest.mark.parametrize("gate", ["coupling", "oo"])
def test_json_view_exits_2_with_the_error_row(
    gate: str,
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(commit(git_sandbox, BROKEN))
    code, out = run(capsys, gate, "pkg", "--json")
    assert code == 2, out
    assert '"file": "pkg/bad.py"' in out


def test_clean_package_still_passes(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(commit(git_sandbox, {"pkg/__init__.py": CLEAN}))
    code, out = run(capsys, "coupling", "pkg", "--threshold")
    assert code == 0, out
    assert "ERROR" not in out


def test_audit_completeness_exits_2_on_an_unbaselined_unparseable_module(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    good = CLEAN + "\n\ndef one() -> int:\n    return 1\n"
    root = commit(git_sandbox, {"pkg/__init__.py": CLEAN, "pkg/a.py": good})
    monkeypatch.chdir(root)
    assert run(capsys, "oo", "pkg", "--update")[0] == 0
    git_sandbox.write("pkg/b.py", "def broken(:\n")
    code, out = run(capsys, "oo", "pkg", "--audit-completeness")
    assert code == 2, out
    assert "incomplete scan: pkg/b.py could not be parsed" in out
