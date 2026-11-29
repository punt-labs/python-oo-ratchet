"""Read the goal declared at the merge base of a ref and HEAD."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.errors import GitError

from .checkoutselection import CheckoutSelection
from .gitrepo import GitRepo
from .goalsettings import GoalSettings

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.summaryports import ScratchTree
    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.source_set import SourceSelection


class BaseGoal:
    """The goal as committed at the merge base, found the way ``goal show`` finds it.

    The ref is resolved to a commit, then to its merge base with HEAD. The
    project config is the nearest pyproject of the selection, resolved
    through links, inside a scratch checkout of that merge base; the work
    tree is never read. A ref that names no commit, a missing merge base (a
    shallow clone) and a malformed goal table are errors, not absence. A base
    with no pyproject, or none holding a goal table, declared no goal.
    """

    _tree: ScratchTree
    _selection: SourceSelection
    _repo: Path

    def __new__(cls, tree: ScratchTree, selection: SourceSelection, repo: Path) -> Self:
        self = super().__new__(cls)
        self._tree = tree
        self._selection = selection
        self._repo = repo
        return self

    def at(self, ref: str) -> tuple[str, GoalSpec | None]:
        """Return the merge-base commit and the goal declared there, if any."""
        sha = self._merge_base(ref)
        with self._tree.open(sha) as scratch:
            aimed = CheckoutSelection(self._selection, self._repo)
            pyproject = aimed.project_at(sha, scratch.root)
            settings = GoalSettings(pyproject)
            return sha, settings.spec() if settings.declared() else None

    def _merge_base(self, ref: str) -> str:
        if ref.startswith("-"):
            raise GitError(f"{ref} is not a commit: a ref cannot start with '-'")
        git = GitRepo.stateless(self._repo)
        commit = git.resolve(ref)
        if commit is None:
            raise GitError(f"{ref} does not name a commit")
        base = git.run(["merge-base", commit, "HEAD"])
        if not base or not base.strip():
            raise GitError(
                f"{ref} has no merge base with HEAD (a shallow clone needs "
                "more history: fetch it)"
            )
        return base.strip()
