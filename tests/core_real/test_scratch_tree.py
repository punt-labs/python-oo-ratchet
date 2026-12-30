"""Trouble while cleaning up is said, and never decides a gate's verdict."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

import pytest

from oo_ratchet.core.adapters import scratchtree
from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.scratchtree import GitScratchTree
from oo_ratchet.core.domain.errors import GitError
from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow


@pytest.fixture
def root(git_sandbox: GitSandbox) -> Path:
    git_sandbox.write("pkg/model.py", "value = 1\n")
    git_sandbox.commit("base")
    return git_sandbox.root


def _no_listing(_root: Path, _args: list[str]) -> list[str]:
    raise GitError("git worktree failed: no such option")


@pytest.mark.skipif(sys.platform != "linux", reason="other systems refuse the name")
def test_a_work_tree_whose_path_is_not_utf8_does_not_stop_a_checkout(
    root: Path, git_sandbox: GitSandbox, tmp_path_factory: pytest.TempPathFactory
) -> None:
    other = tmp_path_factory.mktemp("other") / os.fsdecode(b"caf\xe9")
    git_sandbox.run_git("worktree", "add", "-q", "--detach", str(other), "HEAD")
    with GitScratchTree(root).open("HEAD") as found:
        assert (found.root / "pkg/model.py").is_file()
    assert (other / "pkg/model.py").is_file()


def test_a_listing_that_fails_is_a_warning_and_the_checkout_goes_on(
    root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(scratchtree, "nul_listing", _no_listing)
    with (
        caplog.at_level(logging.WARNING),
        GitScratchTree(root).open("HEAD") as found,
    ):
        assert (found.root / "pkg/model.py").is_file()
    assert "killed runs left" in caplog.text
    assert "no such option" in caplog.text


def test_a_removal_that_fails_is_a_warning_even_when_nothing_can_be_listed(
    root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    real = GitRepo.worktree

    def refuse_remove(
        self: GitRepo, args: list[str], timeout: float = 10
    ) -> subprocess.CompletedProcess[str]:
        if args[0] == "remove":
            return subprocess.CompletedProcess(args, 1, "", "the disk is read-only")
        return real(self, args, timeout)

    monkeypatch.setattr(GitRepo, "worktree", refuse_remove)
    monkeypatch.setattr(scratchtree, "nul_listing", _no_listing)
    with caplog.at_level(logging.WARNING), GitScratchTree(root).open("HEAD") as found:
        tree = found.root
    assert f"could not unregister the scratch worktree {tree}" in caplog.text
    assert "the disk is read-only" in caplog.text

    monkeypatch.undo()
    with GitScratchTree(root).open("HEAD"):
        assert not tree.parent.exists(), "the next run finishes the removal"


@pytest.mark.parametrize("step", ["rmtree", "unregister"])
def test_a_cleanup_cut_short_is_finished_by_the_next_run(
    root: Path, git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """A stop signal can arrive while the run is removing its checkout."""

    def stopped(*_args: object, **_kwargs: object) -> NoReturn:
        raise SystemExit(143)

    with pytest.raises(SystemExit), GitScratchTree(root).open("HEAD") as found:
        if step == "rmtree":
            monkeypatch.setattr(shutil, "rmtree", stopped)
        else:
            monkeypatch.setattr(GitRepo, "worktree", stopped)
    monkeypatch.undo()
    with GitScratchTree(root).open("HEAD"):
        pass
    assert not found.root.parent.exists()
    listing = git_sandbox.run_git("worktree", "list", "--porcelain")
    assert listing.count("worktree ") == 1


def test_a_repository_whose_top_is_the_root_directory_is_checked_out(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_DIR", str(root / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", "/")
    with GitScratchTree(Path("/")).open("HEAD") as found:
        assert (found.root / "pkg/model.py").is_file()
