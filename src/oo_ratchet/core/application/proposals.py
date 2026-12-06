"""The plan loop: ask for a plan, check it, retry only an unparseable reply."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.modelerror import ModelError
from oo_ratchet.core.domain.planlimits import PlanLimits, PlanRejectedError

if TYPE_CHECKING:
    from oo_ratchet.core.domain.causes import Cause
    from oo_ratchet.core.domain.plans import Plan

    from .proposalports import Advisor, ProposalSink

LOG = logging.getLogger(__name__)
_SECURITY = frozenset({"protected-path", "outside-repo"})
# Every ordinary failure a sink can raise; process-control exceptions pass.
_SINK_FAILURES = (
    OSError,
    ArithmeticError,
    AttributeError,
    LookupError,
    RuntimeError,
    TypeError,
    ValueError,
)


@dataclass(frozen=True, slots=True)
class Proposal:
    """How one cause's proposal ended: a plan, or the reason there is none.

    ``outcome`` is ``planned``, ``rejected-protected``, ``rejected-reply`` or
    ``model-error``. ``reason`` is a fixed token, empty when planned.
    """

    outcome: str
    reason: str = ""
    plan: Plan | None = None

    @property
    def steps(self) -> int:
        """Return how many steps the plan holds, 0 when there is none."""
        return len(self.plan.steps) if self.plan else 0

    def log(self) -> None:
        """Log how it ended; a refused path is a security event, so WARNING."""
        if self.reason in _SECURITY:
            LOG.warning("Plan rejected: %s", self.reason)
        else:
            LOG.info("Plan %s", self.outcome)

    def tell(self, sink: ProposalSink | None, duration_ms: float) -> None:
        """Tell ``sink`` how it ended; a sink that fails changes nothing."""
        if sink is None:
            return
        try:
            sink.proposed(self.outcome, self.steps, duration_ms)
        except _SINK_FAILURES as err:
            LOG.warning("Proposal event not recorded: %s", type(err).__name__)


class Proposals:
    """Asks an ``Advisor`` for a plan and fails closed.

    An unparseable reply is retried while ``limits.attempts`` remain. A plan
    that breaks a limit, a model error and a refused path are not retried:
    each is a ``Proposal`` that carries no plan. A request refusal
    (PlanRefusedError) is raised before any call. Writes no file and never
    commits.
    """

    _advisor: Advisor
    _limits: PlanLimits
    _sink: ProposalSink | None

    def __new__(
        cls,
        advisor: Advisor,
        limits: PlanLimits | None = None,
        sink: ProposalSink | None = None,
    ) -> Self:
        """Build the proposer over ``advisor``.

        ``limits`` defaults to ``PlanLimits()``; ``sink``, when given, is told
        how each run ended.
        """
        self = super().__new__(cls)
        self._advisor = advisor
        self._limits = limits or PlanLimits()
        self._sink = sink
        return self

    def run(self, cause: Cause, advice: str) -> Proposal:
        """Return the proposal for ``cause``; raise only PlanRefusedError."""
        started = time.monotonic()
        proposal = self._attempts(cause, advice)
        proposal.log()
        proposal.tell(self._sink, (time.monotonic() - started) * 1000)
        return proposal

    def _attempts(self, cause: Cause, advice: str) -> Proposal:
        proposal = Proposal("rejected-reply", "bad_reply")
        for _ in range(self._limits.attempts):
            try:
                plan = self._advisor.plan(cause, advice)
                self._limits.check(plan)
            except ModelError as err:
                if err.reason != "bad_reply":
                    return Proposal("model-error", err.reason)
                continue
            except PlanRejectedError as err:
                return Proposal(err.outcome, err.reason)
            return Proposal("planned", plan=plan)
        return proposal
