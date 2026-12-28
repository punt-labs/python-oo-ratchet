"""The commit history reader, on real git repositories."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.adapters.commithistory import read_history
from oo_ratchet.core.domain.errors import GitError, IncompleteScanError
from tests.conftest import GitSandbox
from tests.history_repo import HistoryRepo

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.domain.cochange import CoChanges

pytestmark = pytest.mark.slow


@pytest.fixture
def history(git_sandbox: GitSandbox) -> HistoryRepo:
    """Return an empty history over a fresh repository."""
    return HistoryRepo(git_sandbox)


def read(root: Path, *names: str) -> CoChanges:
    """Return the history of the files ``names`` of the repository at ``root``."""
    return read_history(root, [root / name for name in names])


def test_it_counts_the_commits_two_files_share(history: HistoryRepo) -> None:
    history.pad()
    history.change("a.py", "b.py", times=7)
    history.change("a.py")
    found = read(history.root, "a.py", "b.py")
    paths = [history.root / "a.py", history.root / "b.py"]
    assert str(found.tally(paths)) == "changed together in 7 of 8 commits"


def test_a_merge_commit_is_left_out(
    history: HistoryRepo, git_sandbox: GitSandbox
) -> None:
    history.pad()
    history.change("a.py")
    git_sandbox.run_git("checkout", "-q", "-b", "side")
    history.change("b.py")
    git_sandbox.run_git("checkout", "-q", "-")
    history.change("c.txt")
    git_sandbox.run_git("merge", "-q", "--no-ff", "--no-commit", "side")
    git_sandbox.write("a.py", "merged = 1\n")
    git_sandbox.commit("merge side")
    found = read(history.root, "a.py")
    assert len(found.of(history.root / "a.py")) == 1


@pytest.mark.parametrize(("others", "counted"), [(29, 1), (30, 0)])
def test_a_commit_of_more_than_thirty_scanned_files_is_left_out(
    history: HistoryRepo, others: int, counted: int
) -> None:
    history.pad()
    names = ["a.py", *(f"f{n}.py" for n in range(others))]
    history.change(*names)
    found = read(history.root, *names)
    assert len(found.of(history.root / "a.py")) == counted


def test_files_that_are_not_scanned_do_not_make_a_commit_too_large(
    history: HistoryRepo,
) -> None:
    history.pad()
    history.change("a.py", *(f"docs/{n}.md" for n in range(40)))
    found = read(history.root, "a.py")
    assert len(found.of(history.root / "a.py")) == 1


def test_it_follows_a_rename(history: HistoryRepo, git_sandbox: GitSandbox) -> None:
    history.pad()
    history.change("old.py", times=3)
    git_sandbox.run_git("mv", "old.py", "new.py")
    git_sandbox.commit("rename")
    history.change("new.py")
    found = read(history.root, "new.py")
    assert len(found.of(history.root / "new.py")) == 5


def test_a_deleted_file_of_the_same_name_is_another_file(
    history: HistoryRepo, git_sandbox: GitSandbox
) -> None:
    history.pad()
    history.change("a.py", times=3)
    git_sandbox.run_git("rm", "-q", "a.py")
    git_sandbox.commit("remove")
    history.change("a.py")
    found = read(history.root, "a.py")
    assert len(found.of(history.root / "a.py")) == 1


def test_fewer_than_twenty_commits_is_no_evidence(history: HistoryRepo) -> None:
    history.change("a.py", times=19)
    assert not read(history.root, "a.py").of(history.root / "a.py")


def test_twenty_commits_are_evidence(history: HistoryRepo) -> None:
    history.change("a.py", times=20)
    assert len(read(history.root, "a.py").of(history.root / "a.py")) == 20


def test_a_shallow_clone_is_no_evidence(
    history: HistoryRepo,
    git_sandbox: GitSandbox,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    history.change("a.py", times=30)
    clone = tmp_path_factory.mktemp("shallow") / "clone"
    url = history.root.as_uri()
    git_sandbox.run_git("clone", "-q", "--depth", "25", url, str(clone))
    assert not read(clone, "a.py").of(clone / "a.py")


def test_a_repository_without_a_commit_is_no_evidence(history: HistoryRepo) -> None:
    assert not read(history.root, "a.py").of(history.root / "a.py")


def test_outside_a_repository_is_no_evidence(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path_factory.mktemp("plain")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(root.parent))
    assert not read(root, "a.py").of(root / "a.py")


def test_a_git_error_fails_the_read(history: HistoryRepo) -> None:
    history.pad()
    for stored in (history.root / ".git" / "objects").glob("??/*"):
        stored.chmod(0o600)
        stored.write_bytes(b"broken")
    with pytest.raises((GitError, IncompleteScanError)):
        read(history.root, "a.py")
