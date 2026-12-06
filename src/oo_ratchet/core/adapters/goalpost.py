"""Compare the goal in the work tree with the one at the merge base of a ref."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.application.goalguard import GoalGuard
from oo_ratchet.core.domain.errors import GitError

from .basegoal import BaseGoal
from .gitrepo import GitRepo
from .goalconfig import GoalConfig
from .scratchtree import GitScratchTree

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalguard import Guarded
    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.source_set import SourceSelection


class GoalPost:
    """The goalpost guard of one source selection: did its goal loosen?"""

    _selection: SourceSelection

    def __new__(cls, selection: SourceSelection) -> Self:
        """Bind the source ``selection`` whose goal is guarded."""
        self = super().__new__(cls)
        self._selection = selection
        return self

    def spec(self) -> GoalSpec:
        """Return the goal the work tree declares; raises when it declares none."""
        config = GoalConfig(self._selection.layer_settings(parse=False).path)
        config.llm()  # show and propose refuse a bad [goal.llm] table, used or not
        return config.spec()

    def check(self, ref: str | None, now: GoalSpec) -> Guarded | None:
        """Return how ``now`` loosened the goal at the merge base of ``ref``.

        ``None`` without a ref: there is no base to compare with. Raises
        GitError when the selection is not in a repository, the ref names no
        commit or has no merge base with HEAD, or the base goal is unreadable.
        """
        if ref is None:
            return None
        selection = self._selection
        root = GitRepo.stateless(selection.anchor).root
        if root is None or not selection.inside(root):
            msg = f"--base-ref needs {selection} inside a git repository"
            raise GitError(msg)
        return GoalGuard(BaseGoal(GitScratchTree(root), selection, root)).check(
            ref, now
        )


class GuardedReport:
    """A ``goal show`` report with what the guard found added to it.

    Text gains one ``WARNING`` line per kind of loosening. JSON always gains
    ``target_changed``; when true it also gains ``target_base`` and
    ``target_changes``. A loosened target never changes the exit code; a base
    that cannot be read exits 2.
    """

    _guarded: Guarded | None
    _json: bool

    def __new__(cls, guarded: Guarded | None, *, as_json: bool) -> Self:
        """Bind the guard's finding (``None`` without a base) and the output format."""
        self = super().__new__(cls)
        self._guarded = guarded
        self._json = as_json
        return self

    def apply(self, report: tuple[list[str], int]) -> tuple[list[str], int]:
        """Return ``report`` with the guard's finding added."""
        lines, code = report
        guarded = self._guarded
        if not self._json:
            return ([*lines, *guarded.warnings()] if guarded else lines), code
        document = json.loads(lines[0])
        document["target_changed"] = bool(guarded and guarded.changes)
        if guarded and guarded.changes:
            document["target_base"] = guarded.base
            document["target_changes"] = [
                {"kind": c.kind, "detail": c.detail} for c in guarded.changes
            ]
        return [json.dumps(document, sort_keys=True), *lines[1:]], code
