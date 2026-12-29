"""Read the declared goal from the project config inside a checkout of a commit."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.goalspec import GoalConfigError

from .checkoutselection import CheckoutSelection
from .goalsettings import GoalSettings

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.summaryports import ScratchTree
    from oo_ratchet.core.domain.goalspec import GoalSpec
    from oo_ratchet.source_set import SourceSelection


def head_goal(tree: ScratchTree, selection: SourceSelection, repo: Path) -> GoalSpec:
    """Return the goal as committed at HEAD, found the way ``goal show`` finds it.

    ``tree`` opens HEAD, ``selection`` picks the sources in it, and ``repo``
    is the repository the selection is checked out from. The project config is
    the nearest pyproject of the selection, resolved through links, inside a
    scratch checkout of HEAD. The work tree is never consulted, so the
    allowance and the layer rules come from one project.

    The goal is validated; raises when HEAD declares none.
    """
    with tree.open("HEAD") as scratch:
        aimed = CheckoutSelection(selection, repo).at("HEAD", scratch.root)
        return GoalSettings(aimed.layer_settings(parse=False).path).spec()


def commit_goal(aimed: SourceSelection, sha: str) -> GoalSpec | None:
    """Return the goal ``sha`` declares, ``None`` when it holds no goal table.

    ``aimed`` is the selection inside a checkout of ``sha``. A config that
    cannot be read, or a goal table that cannot be validated, raises and names
    the commit.
    """
    settings = GoalSettings(aimed.layer_settings(parse=False).path)
    try:
        return settings.spec() if settings.present() else None
    except (GoalConfigError, StateError) as exc:
        msg = f"at {sha}: {exc}"
        raise GoalConfigError(msg) from exc
