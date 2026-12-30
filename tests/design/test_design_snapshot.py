"""Real worktree cleanup with simulated slow or failed Git checkouts."""

from __future__ import annotations

import subprocess
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch

import pytest

from oo_ratchet.core.adapters.gitprocess import run_bytes, run_text
from oo_ratchet.core.domain.errors import GitError
from oo_ratchet.design.enforcement.gitio import ShadowTree
from tests.design.test_design_shadow import git, seed


def is_worktree_add(args: list[str]) -> bool:
    """Return whether args run git worktree add, whatever options come first."""
    return ("worktree", "add") in pairwise(args)


@pytest.fixture
def repo(tmp_path: Path) -> ShadowTree:
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "pkg").mkdir()
    seed(tmp_path, {"model.py": "value = 1\n"})
    return ShadowTree(tmp_path)


@pytest.mark.parametrize(
    "mode",
    ["success", "timeout", "locked-timeout", "error", "early-error", "body-error"],
)
def test_checkout_timeout_and_cleanup(repo: ShadowTree, mode: str) -> None:
    root = repo.root_over([], "not a repository")
    before = git(root, "worktree", "list", "--porcelain")
    calls: list[tuple[list[str], float]] = []
    trees: list[Path] = []

    def checkout(
        args: list[str],
        *,
        cwd: Path | None,
        timeout: float,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        calls.append((args, timeout))
        adding = is_worktree_add(args)
        if adding:
            trees.append(Path(args[-2]))
            if mode == "early-error":
                return subprocess.CompletedProcess(args, 1, "", "checkout failed")
        result = run_text(args, cwd=cwd, timeout=timeout, env=env)
        if adding and mode in {"timeout", "locked-timeout", "error"}:
            (trees[-1] / "untracked.txt").write_text("partial checkout\n")
            (trees[-1] / "pkg/model.py").unlink()
            if mode == "locked-timeout":
                git(root, "worktree", "lock", str(trees[-1]))
            if mode == "error":
                return subprocess.CompletedProcess(args, 1, "", "checkout failed")
            raise subprocess.TimeoutExpired(args, timeout)
        return result

    def listing(
        args: list[str], *, cwd: Path | None, timeout: float
    ) -> subprocess.CompletedProcess[bytes]:
        calls.append((args, timeout))
        return run_bytes(args, cwd=cwd, timeout=timeout)

    with (
        patch("oo_ratchet.core.adapters.gitrepo.run_text", side_effect=checkout),
        patch("oo_ratchet.core.adapters.nullisting.run_bytes", side_effect=listing),
    ):
        if mode == "success":
            with repo.checkout("HEAD") as tree:
                assert (tree / "pkg/model.py").read_text() == "value = 1\n"
        else:
            error = ValueError if mode == "body-error" else GitError
            with pytest.raises(error), repo.checkout("HEAD") as tree:
                (tree / "untracked.txt").write_text("scan interrupted\n")
                raise ValueError("scan failed")
        assert repo.fork_point("HEAD")

    assert git(root, "worktree", "list", "--porcelain") == before
    assert all(not tree.exists() for tree in trees)
    assert [timeout for args, timeout in calls if is_worktree_add(args)] == [300]
    assert all(timeout == 10 for args, timeout in calls if not is_worktree_add(args))
