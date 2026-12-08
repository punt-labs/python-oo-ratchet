"""git refusing the checkout is an error, not "outside a repository"."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.incomplete_scan.scan_cli import CLEAN, commit, run

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

GATES = [
    ("coupling", "show", "pkg", "--per-file"),
    ("oo", "check", "pkg"),
    ("suppressions", "check", "pkg"),
]


@pytest.mark.parametrize("argv", GATES)
def test_dubious_ownership_exits_2_with_gits_message(
    argv: tuple[str, ...],
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = commit(git_sandbox, {"pkg/__init__.py": CLEAN})
    monkeypatch.chdir(root)
    # git's own test switch: every repository looks owned by someone else.
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    # A CI runner's global config trusts every directory (actions/checkout
    # sets safe.directory '*'), which would hide the refusal.
    empty = root.parent / "empty-gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    code, out = run(capsys, *argv)
    assert code == 2, out
    assert "incomplete scan: git refused the repository" in out
    assert "dubious ownership" in out


def test_unsupported_repository_format_exits_2(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = commit(git_sandbox, {"pkg/__init__.py": CLEAN})
    git_sandbox.run_git("config", "core.repositoryformatversion", "99")
    monkeypatch.chdir(root)
    code, out = run(capsys, "oo", "show", "pkg", "--per-file")
    assert code == 2, out
    assert "incomplete scan: git refused the repository" in out


def test_outside_any_repository_still_scans(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text(CLEAN)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    code, out = run(capsys, "coupling", "show", "pkg", "--per-file")
    assert code == 0, out
    assert "incomplete scan" not in out
