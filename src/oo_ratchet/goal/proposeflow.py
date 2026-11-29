"""The work of ``goal propose``: measure, pick a cause, ask for its plan."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.goalconfig import GoalConfig
from oo_ratchet.core.adapters.goalpost import GoalPost
from oo_ratchet.core.adapters.planview import PlanView
from oo_ratchet.core.adapters.proposalsession import ProposalSession
from oo_ratchet.core.application.goalplanner import DefaultPlanner

from .failures import GoalInputError
from .measured import require_directories, standings_of

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalplanner import Step
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.core.domain.standings import Standings
    from oo_ratchet.source_set import SourceSelection


class ProposeFlow:
    """Plan the fix of one cause with a language model; write no file.

    Two consents are needed: the key variable the settings name is set, and
    the verb is run. ``enabled = false`` forbids it. Each refusal happens
    before any network use.
    """

    _selection: SourceSelection
    _cause: str | None
    _dry_run: bool
    _json: bool
    _sink: ProposalSink | None

    def __new__(
        cls,
        selection: SourceSelection,
        cause: str | None,
        *,
        dry_run: bool,
        as_json: bool,
        sink: ProposalSink | None = None,
    ) -> Self:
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
        root = pyproject.resolve().parent
        session = ProposalSession(
            GoalConfig(pyproject).llm(),
            [str(f.resolve().relative_to(root)) for f in selection.files()],
            {m: r for s in standings.each for m, r in s.rings.items()},
            root,
        )
        session.permit()
        step = self._step(standings)
        if step is None:
            return ["Nothing to propose: no gaps are left to fix."], 0
        if self._dry_run:
            return session.preview(step.cause, step.advice), 0
        view = PlanView(step.cause.id, session.ask(step.cause, step.advice, self._sink))
        lines = [view.json_text()] if self._json else view.lines()
        return lines, view.exit_code

    def _step(self, standings: Standings) -> Step | None:
        planner = DefaultPlanner()
        if self._cause is not None:
            return planner.step(standings, self._cause)
        steps = planner.steps(standings)
        return steps[0] if steps else None
