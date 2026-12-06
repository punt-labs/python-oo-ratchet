"""The work of ``goal propose``: measure, pick a cause, ask for its plan."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.goalconfig import GoalConfig
from oo_ratchet.core.adapters.goalpost import GoalPost
from oo_ratchet.core.adapters.planview import PlanView, PreviewView
from oo_ratchet.core.adapters.proposalsession import ProposalSession
from oo_ratchet.core.application.proposals import Proposal

from .causestep import CauseStep
from .failures import GoalInputError
from .measured import require_directories, standings_of
from .scanmodules import scanned_modules

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.source_set import SourceSelection


class ProposeFlow:
    """Plan the fix of one cause with a language model; write no file.

    Two consents are needed: the key variable the settings name is set, and
    the verb is run. ``enabled = false`` forbids it. Each refusal happens
    before any network use.
    """

    _selection: SourceSelection
    _cause: str
    _dry_run: bool
    _json: bool
    _sink: ProposalSink | None

    def __new__(
        cls,
        selection: SourceSelection,
        cause: str,
        *,
        dry_run: bool,
        as_json: bool,
        sink: ProposalSink | None = None,
    ) -> Self:
        """Bind the selection, the cause and the dry-run, JSON and sink settings."""
        self = super().__new__(cls)
        self._selection = selection
        self._cause = cause
        self._dry_run = dry_run
        self._json = as_json
        self._sink = sink
        return self

    def report(self) -> tuple[list[str], int]:
        """Return the plan lines and the exit code."""
        selection = self._selection
        if not selection.anchor.exists():
            msg = f"Not found: {selection}"
            raise GoalInputError(msg)
        require_directories(selection)
        pyproject = selection.layer_settings(parse=False).path
        if pyproject is None:
            msg = "no pyproject.toml found: declare [tool.oo-ratchet.goal]"
            raise GoalInputError(msg)
        spec = GoalPost(selection).spec()
        standings = standings_of(spec, selection)
        root = pyproject.absolute().parent
        session = ProposalSession(
            GoalConfig(pyproject).llm(),
            scanned_modules(selection, root),
            {m: r for s in standings.each for m, r in s.rings.items()},
            root,
        )
        session.permit()
        step = CauseStep(selection, standings).of(self._cause)
        if step is None:
            return self._shown(PlanView(self._cause, Proposal("nothing-to-propose")))
        if self._dry_run:
            size, request = session.preview(step.cause, step.advice)
            return self._shown(PreviewView(step.cause.id, size, request))
        proposal = session.ask(step.cause, step.advice, self._sink)
        view = PlanView(step.cause.id, proposal)
        lines = [view.json_text()] if self._json else view.lines()
        return lines, view.exit_code

    def _shown(self, view: PlanView | PreviewView) -> tuple[list[str], int]:
        """Return ``view`` as one JSON object under ``--json``, else as text; exit 0."""
        return ([view.json_text()] if self._json else view.lines()), 0
