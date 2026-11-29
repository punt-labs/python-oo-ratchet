"""``oo-ratchet goal propose SRC``: ask a model for the plan to fix one cause."""

from __future__ import annotations

from typing import Self

from oo_ratchet.core.adapters.proposalsession import ProposalRefusedError
from oo_ratchet.gate_command import Flag, GateOptions, GateSpec, Kind, Report
from oo_ratchet.source_set import SourceSelection

from .failures import UNANSWERABLE, GoalInputError
from .proposeflow import ProposeFlow

REFUSALS: tuple[type[Exception], ...] = (*UNANSWERABLE, ProposalRefusedError)
PROPOSE_SPEC = GateSpec(
    prog="oo-ratchet goal propose",
    description="ask a model for a step-by-step plan to fix the next cause",
    actions=(),
    modifiers=(
        Flag("--json", Kind.SWITCH, "emit one JSON object"),
        Flag("--cause", Kind.OPTIONAL, "plan this cause, not the first", "ID"),
        Flag(
            "--dry-run-prompt",
            Kind.SWITCH,
            "print the request that would be sent, and send nothing",
        ),
    ),
)


class GoalProposeRun:
    """``goal propose``: every refusal is exit 2, before any network use."""

    _opts: GateOptions

    def __new__(cls, options: GateOptions) -> Self:
        self = super().__new__(cls)
        self._opts = options
        return self

    def run(self) -> Report:
        """Return the plan lines and the exit code, or raise GoalInputError."""
        try:
            return ProposeFlow(
                SourceSelection(self._opts.src),
                self._opts.cause,
                dry_run=self._opts.dry_run_prompt,
                as_json=self._opts.json,
            ).report()
        except REFUSALS as exc:
            raise GoalInputError(str(exc)) from exc
