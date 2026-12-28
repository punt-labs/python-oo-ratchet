"""Renames across branches, user configuration and git failures."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.adapters.commithistory import read_history
from oo_ratchet.core.domain.errors import GitError
from tests.conftest import GitSandbox
from tests.history_repo import HistoryRepo
from tests.programs import program

if TYPE_CHECKING:
    from oo_ratchet.core.domain.cochange import CoChanges

pytestmark = pytest.mark.slow

ABC = ("a.py", "b.py", "c.py")


@pytest.fixture
def history(tmp_path: Path) -> HistoryRepo:
    """Return a repository with twenty commits to an unscanned file."""
    root = tmp_path / "repo"
    root.mkdir()
    sandbox = GitSandbox(root)
    sandbox.run_git("symbolic-ref", "HEAD", "refs/heads/main")
    repo = HistoryRepo(sandbox)
    repo.pad()
    return repo


def read(history: HistoryRepo, *names: str) -> CoChanges:
    return read_history(history.root, [history.root / n for n in names or ABC])


def tally(history: HistoryRepo, *names: str) -> str:
    return str(read(history).tally([history.root / n for n in names or ABC]))


def body(history: HistoryRepo, *names: str) -> None:
    """Give each file enough lines for git to see a rename through edits."""
    for name in names:
        lines = "".join(f"{Path(name).stem}_{i} = {i}\n" for i in range(40))
        (history.root / name).write_text(lines)
    history.commit("bodies")


def test_a_rename_on_main_keeps_the_commits_of_a_side_branch(
    history: HistoryRepo,
) -> None:
    body(history, "old.py")
    history.change("old.py", "b.py", "c.py", times=5)
    history.branch("feature")
    history.change("old.py", times=15)
    history.back()
    history.rename("old.py", "a.py")
    history.merge("feature")
    assert len(read(history).of(history.root / "a.py")) == 22


def test_a_rename_on_a_side_branch_keeps_the_commits_of_main(
    history: HistoryRepo,
) -> None:
    body(history, "old.py")
    history.change("old.py", "b.py", "c.py", times=5)
    history.branch("feature")
    history.rename("old.py", "a.py")
    history.back()
    history.change("old.py", times=15)
    history.merge("feature")
    assert len(read(history).of(history.root / "a.py")) == 22


def test_a_file_added_on_both_sides_keeps_both_histories(
    history: HistoryRepo,
) -> None:
    history.change("b.py", "c.py")
    history.branch("side")
    history.change("a.py")
    added = history.git("rev-parse", "HEAD").strip()
    history.back()
    history.change("z.txt")
    history.git("cherry-pick", added)
    history.change("a.py", times=12)
    history.back()
    history.change("w.txt")
    history.change(*ABC, times=5)
    history.back()
    history.merge("side", "-X", "ours")
    assert len(read(history).of(history.root / "a.py")) == 19


def test_a_file_a_branch_adds_is_certain(history: HistoryRepo) -> None:
    history.branch("feature")
    history.change(*ABC, times=3)
    history.back()
    history.change("z.txt")
    history.merge("feature")
    assert tally(history) == "changed together in 3 of 3 commits"


def test_two_accounts_of_one_name_leave_the_file_out(history: HistoryRepo) -> None:
    body(history, "a.py")
    history.change("b.py", "c.py")
    history.branch("side")
    history.git("rm", "-q", "a.py")
    history.commit("delete")
    history.back()
    history.change("a.py")
    history.merge("side", "-s", "ours")
    found = read(history)
    assert not found.of(history.root / "a.py")
    assert found.of(history.root / "b.py")


def test_a_file_re_added_by_a_merge_starts_over(history: HistoryRepo) -> None:
    history.change(*ABC, times=6)
    history.git("rm", "-q", *ABC)
    history.commit("remove")
    history.branch("side")
    history.change("x.txt")
    history.back()
    history.change("y.txt")
    history.git("merge", "-q", "--no-ff", "--no-commit", "side")
    for name in ABC:
        (history.root / name).write_text("again = 1\n")
    history.commit("merge adds them")
    history.change(*ABC, times=2)
    assert tally(history) == "changed together in 2 of 2 commits"


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("diff.renameLimit", "1"),
        ("diff.renames", "false"),
        ("core.bigFileThreshold", "1"),
        ("log.showSignature", "true"),
        ("diff.relative", "true"),
        ("log.decorate", "full"),
        ("log.abbrevCommit", "true"),
        ("log.diffMerges", "first-parent"),
        ("color.ui", "always"),
    ],
)
def test_user_configuration_does_not_change_the_result(
    history: HistoryRepo, setting: str, value: str
) -> None:
    olds = ("o0.py", "o1.py", "o2.py")
    body(history, *olds)
    history.change(*olds, times=3)
    for old, new in zip(olds, ABC, strict=True):
        history.git("mv", old, new)
    history.change(*ABC)
    history.git("config", setting, value)
    assert tally(history) == "changed together in 5 of 5 commits"


def test_git_dir_in_the_environment_does_not_move_the_root(
    history: HistoryRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    (history.root / "pkg").mkdir()
    history.change("pkg/a.py", times=3)
    # git runs a hook at the top of the work tree.
    monkeypatch.chdir(history.root)
    monkeypatch.setenv("GIT_DIR", str(history.root / ".git"))
    package = history.root / "pkg"
    found = read_history(package, [package / "a.py"])
    assert len(found.of(package / "a.py")) == 3


def test_files_outside_the_repository_are_logged(
    history: HistoryRepo, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO):
        read_history(history.root, [tmp_path / "elsewhere.py"])
    assert "no scanned file is inside" in caplog.text


@pytest.mark.parametrize("damage", ["", "garbage\n", None])
def test_a_branch_that_cannot_be_read_is_an_error(
    history: HistoryRepo, damage: str | None
) -> None:
    ref = history.root / ".git" / "refs" / "heads" / "main"
    if damage is None:
        ref.chmod(0)
    else:
        ref.write_text(damage)
    with pytest.raises(GitError):
        read(history)


def test_a_branch_with_no_commit_yet_is_no_evidence(
    history: HistoryRepo, caplog: pytest.LogCaptureFixture
) -> None:
    history.git("checkout", "-q", "--orphan", "new")
    with caplog.at_level(logging.INFO):
        read(history)
    assert "no commit" in caplog.text


@pytest.mark.parametrize("word", ["--is-shallow-repository", " log "])
def test_a_git_command_that_fails_is_an_error(
    history: HistoryRepo,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    word: str,
) -> None:
    shim = tmp_path / "shim"
    shim.mkdir()
    script = shim / "git"
    script.write_text(
        f'#!/bin/sh\ncase " $* " in *"{word}"*) echo "fatal: simulated" >&2; '
        f'exit 128;; esac\nexec {program("git")} "$@"\n'
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim}:{Path(str(shutil.which('git'))).parent}")
    with pytest.raises(GitError, match="simulated"):
        read(history)


def test_a_shallow_clone_is_logged_as_shallow(
    history: HistoryRepo, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    history.change("a.py", times=5)
    clone = tmp_path / "clone"
    history.git("clone", "-q", "--depth", "22", history.root.as_uri(), str(clone))
    with caplog.at_level(logging.INFO):
        read_history(clone, [clone / "a.py"])
    assert "the clone is shallow" in caplog.text


def test_a_short_history_is_logged_with_what_is_counted(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    repo = HistoryRepo(GitSandbox(tmp_path))
    repo.change("a.py", times=19)
    with caplog.at_level(logging.INFO):
        read(repo)
    assert "fewer than 20 commits, merges not counted" in caplog.text


def test_tests_in_the_package_do_not_make_a_commit_too_large(
    history: HistoryRepo,
) -> None:
    names = [f"f{n}.py" for n in range(20)]
    history.change(*names, *(f"test_{n}" for n in names))
    found = read(history, *names, *(f"test_{n}" for n in names))
    assert len(found.of(history.root / "f0.py")) == 1


def test_git_dir_away_from_the_work_tree_is_logged(
    history: HistoryRepo,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    (history.root / "pkg").mkdir()
    history.change("pkg/a.py", times=3)
    monkeypatch.chdir(history.root.parent)
    monkeypatch.setenv("GIT_DIR", str(history.root / ".git"))
    with caplog.at_level(logging.INFO):
        read_history(history.root, [history.root / "pkg" / "a.py"])
    assert "no commit names a scanned file" in caplog.text


def empty(history: HistoryRepo, message: str = "nothing") -> None:
    """Commit no file at all."""
    history.git("commit", "-q", "--allow-empty", "--allow-empty-message", "-m", message)


def test_commits_that_change_no_file_change_no_count(tmp_path: Path) -> None:
    repo = HistoryRepo(GitSandbox(tmp_path))
    empty(repo, "first")
    repo.change(*ABC)
    empty(repo)
    empty(repo, "")
    repo.change(*ABC)
    repo.branch("side")
    empty(repo, "on the side")
    repo.back()
    empty(repo, "on main")
    repo.merge("side")
    repo.pad()
    repo.change(*ABC)
    empty(repo, "last")
    assert tally(repo) == "changed together in 3 of 3 commits"


@pytest.mark.parametrize("subject", ["M\ta.py", "A", "R100", "commit 0000", ""])
def test_a_subject_that_looks_like_git_output_is_a_subject(
    history: HistoryRepo, subject: str
) -> None:
    history.change(*ABC)
    empty(history, subject)
    history.change(*ABC)
    for name in ABC:
        with (history.root / name).open("a") as handle:
            handle.write("more = 1\n")
    history.git("add", "-A")
    history.git("commit", "-q", "--allow-empty-message", "-m", subject)
    assert tally(history) == "changed together in 3 of 3 commits"


def test_a_change_of_file_mode_is_a_change(history: HistoryRepo) -> None:
    history.change(*ABC)
    for name in ABC:
        (history.root / name).chmod(0o755)
    history.commit("modes")
    assert tally(history) == "changed together in 2 of 2 commits"


@pytest.mark.parametrize("subject", ["M", ""])
def test_a_commit_whose_only_change_is_not_shown_reads_as_empty(
    history: HistoryRepo, subject: str
) -> None:
    history.change(*ABC)
    pointer = history.git("rev-parse", "HEAD").strip()
    history.git("update-index", "--add", "--cacheinfo", f"160000,{pointer},sub")
    history.git("commit", "-q", "--allow-empty-message", "-m", subject)
    history.git("config", "diff.ignoreSubmodules", "all")
    history.change(*ABC)
    assert tally(history) == "changed together in 2 of 2 commits"
