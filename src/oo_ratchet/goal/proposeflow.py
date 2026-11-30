"""The work of ``goal propose``: measure, pick a cause, ask for its plan."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.goalconfig import GoalConfig
from oo_ratchet.core.adapters.goalfixes import FixRequest
from oo_ratchet.core.adapters.goalpost import GoalPost
from oo_ratchet.core.adapters.planview import PlanView, PreviewView
from oo_ratchet.core.adapters.proposalsession import ProposalSession
from oo_ratchet.core.application.goalplanner import DefaultPlanner
from oo_ratchet.core.application.proposals import Proposal
from oo_ratchet.core.domain.remedies import Remedies

from .failures import GoalInputError
from .measured import require_directories, standings_of

if TYPE_CHECKING:
    from pathlib import Path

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
        root = pyproject.absolute().parent
        session = ProposalSession(
            GoalConfig(pyproject).llm(),
            self._modules(selection, root),
            {m: r for s in standings.each for m, r in s.rings.items()},
            root,
        )
        session.permit()
        step = self._step(standings)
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

    @staticmethod
    def _modules(selection: SourceSelection, root: Path) -> dict[str, list[str]]:
        """Map each scanned module's key, bare and package-qualified, to its path.

        The layers gauge names a module ``app.kernel`` while the design gauge
        names it ``kernel``, so both spellings point at the file.
        """
        prefix = selection.package_name
        modules: dict[str, list[str]] = {}
        for path in selection.files():
            relative = os.path.relpath(path.absolute(), root)
            if relative.startswith(".."):
                continue
            key = selection.key_for(path)
            qualified = prefix if key == "__init__" else f"{prefix}.{key}"
            for name in (key, qualified):
                modules.setdefault(name, []).append(relative)
        return modules

    def _step(self, standings: Standings) -> Step | None:
        source = FixRequest.arguments(self._selection.roots, self._selection.namespace)
        planner = DefaultPlanner(Remedies(source=source))
        if self._cause is not None:
            return planner.step(standings, self._cause)
        steps = planner.steps(standings)
        return steps[0] if steps else None
