"""Read the goal declared at the merge base of a ref and HEAD."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.changes import Diff
from oo_ratchet.core.domain.errors import GitError

from . import layertablefile
from .checkoutselection import CheckoutError, CheckoutSelection
from .gitrepo import GitRepo
from .goalsettings import GoalSettings
from .stablepaths import RepoPaths

if TYPE_CHECKING:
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
        """Bind the scratch-checkout source, the source selection and the repository."""
        self = super().__new__(cls)
        self._tree = tree
        self._selection = selection
        self._repo = repo
        return self

    def at(self, ref: str) -> tuple[str, GoalSpec | None]:
        """Return the merge-base commit and the goal declared there, if any."""
        sha = self._merge_base(ref)
        with self._tree.open(sha) as scratch:
            settings = GoalSettings(self._pyproject(sha, scratch.root))
            return sha, settings.spec() if settings.declared() else None

    def _pyproject(self, sha: str, checkout: Path) -> Path | None:
        """Return the nearest pyproject of the selection inside ``checkout``.

        ``None`` when the commit has no pyproject.toml of its own, whatever
        its source directories hold: only the project config is read. Raises
        CheckoutError for a pyproject link that resolves outside the checkout.
        A pyproject.toml renamed since the commit is read under its old name,
        so that renaming a project does not hide its goal.
        """
        start = CheckoutSelection(self._selection, self._repo).config_path(checkout)
        found = layertablefile.read(start, None, parse=False).path
        found = self._followed(sha, checkout, found)
        if found is None or found.resolve().is_relative_to(checkout.resolve()):
            return found
        lexical = Path(os.path.normpath(found.absolute()))
        if lexical.is_relative_to(checkout.absolute()) or lexical.is_relative_to(
            checkout.resolve()
        ):
            msg = f"{found.name} at {sha} resolves outside its checkout; it is not read"
            raise CheckoutError(msg)
        return None

    def _followed(self, sha: str, checkout: Path, found: Path | None) -> Path | None:
        """Return where the work tree's pyproject was in ``checkout``, else ``found``.

        ``found`` is the pyproject above the source's path at the base. It is
        kept when the source was already there under its goal, and when git did
        not rename the work tree's pyproject.
        """
        selection = self._selection
        config = layertablefile.nearest(selection.project or selection.anchor)
        name = None if config is None else RepoPaths(self._repo).relative(config)
        if name is None:
            return found
        source = RepoPaths(self._repo).relative(selection.anchor)
        there = source is not None and (checkout / source).exists()
        if there and GoalSettings(found).declared():
            return found
        moved = self._renamed_projects(sha).get(name.as_posix())
        return found if moved is None else checkout / moved

    def _renamed_projects(self, sha: str) -> dict[str, str]:
        """Return the pyproject files renamed since ``sha``, new name to old.

        Only they are compared, so that no other file can fail the guard.
        """
        paths = ":(glob)**/pyproject.toml"
        args = ["diff", "--name-status", "-M", sha, "--", paths]
        out = GitRepo(self._repo).run(args)
        if out is None:
            raise GitError(f"git diff against {sha} failed")
        return Diff.from_name_status(out).renames

    def _merge_base(self, ref: str) -> str:
        if ref.startswith("-"):
            raise GitError(f"{ref} is not a commit: a ref cannot start with '-'")
        git = GitRepo(self._repo)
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
