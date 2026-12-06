"""``oo-ratchet goal propose SRC``: ask a model for the plan to fix one cause."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.proposalsession import ProposalRefusedError
from oo_ratchet.gate_command import Flag, GateOptions, GateSpec, Kind, Report
from oo_ratchet.source_set import SourceSelection

from .failures import UNANSWERABLE, GoalInputError
from .flows import Ask, flow_for

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink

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
    _sink: ProposalSink | None

    def __new__(cls, options: GateOptions, sink: ProposalSink | None = None) -> Self:
        """Bind the parsed options and an optional sink that receives the proposal."""
        self = super().__new__(cls)
        self._opts = options
        self._sink = sink
        return self

    def run(self) -> Report:
        """Return the plan lines and the exit code, or raise GoalInputError."""
        self._require_source()
        try:
            ask = Ask(self._opts.dry_run_prompt, self._opts.json, self._sink)
            selection = SourceSelection(self._opts.src)
            return flow_for(selection, self._opts.cause, ask).report()
        except REFUSALS as exc:
            raise GoalInputError(str(exc)) from exc

    def _require_source(self) -> None:
        """Refuse a missing source; "cannot tell" raises IncompleteScanError."""
        if not self._opts.present:
            msg = f"Not found: {self._opts.src}"
            raise GoalInputError(msg)
