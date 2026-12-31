"""Read the goal declared at the merge base of a ref and HEAD."""

from __future__ import annotations

import os
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Self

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

PYPROJECT = "pyproject.toml"


class BaseGoal:
    """The goal as committed at the merge base, found the way ``goal show`` finds it.

    The ref is resolved to a commit, then to its merge base with HEAD. The
    project config is the nearest pyproject of the selection, resolved
    through links, inside a scratch checkout of that merge base. The work tree
    only says where the project is now: one that moved since is looked up in
    the project its files came from. A ref that names no commit, a missing merge base (a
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
        """
        start = self._start(sha, checkout)
        found = layertablefile.read(start, None, parse=False).path
        if found is None or found.resolve().is_relative_to(checkout.resolve()):
            return found
        lexical = Path(os.path.normpath(found.absolute()))
        if lexical.is_relative_to(checkout.absolute()) or lexical.is_relative_to(
            checkout.resolve()
        ):
            msg = f"{found.name} at {sha} resolves outside its checkout; it is not read"
            raise CheckoutError(msg)
        return None

    def _start(self, sha: str, checkout: Path) -> Path:
        """Return where the lookup of the project config starts in ``checkout``.

        The selection's own path when the commit has it: the config found there
        covered it. Else the project its files came from, if that has moved.
        """
        start = CheckoutSelection(self._selection, self._repo).config_path(checkout)
        now = self._selection.layer_settings(parse=False).path
        placed = None if now is None else RepoPaths(self._repo).relative(now)
        if start.exists() or placed is None:
            return start
        former = self._former(sha, checkout, Path(placed.parent))
        return start if former is None else checkout / former

    def _former(self, sha: str, checkout: Path, project: Path) -> Path | None:
        """Return the project most files now in ``project`` were renamed from.

        Only a project whose pyproject has left its place counts: one that is
        still there gave files away and keeps its goal. ``None`` when no file
        came from one, so ``project`` is new.
        """
        diff = GitRepo(self._repo).changes_since(sha)
        left = {
            Path(path).parent
            for path in diff.touched | set(diff.renames.values())
            if Path(path).name == PYPROJECT
            and (checkout / path).is_file()
            and not (self._repo / path).exists()
        }
        homes = Counter(
            home
            for new, old in diff.renames.items()
            if Path(new).is_relative_to(project)
            and (home := self._home(Path(old), checkout)) in left
        )
        return max(sorted(homes), key=homes.__getitem__) if homes else None

    @staticmethod
    def _home(old: Path, checkout: Path) -> Path | None:
        """Return the project folder that held the file ``old`` in ``checkout``."""
        holders = (p for p in old.parents if (checkout / p / PYPROJECT).is_file())
        return next(holders, None)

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
