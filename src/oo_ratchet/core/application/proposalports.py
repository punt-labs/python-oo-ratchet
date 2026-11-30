"""What the plan loop needs: an advisor to ask and a sink to tell."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from oo_ratchet.core.domain.causes import Cause
    from oo_ratchet.core.domain.plans import Plan


class Advisor(Protocol):
    """Asks for the plan to fix one cause."""

    def plan(self, cause: Cause, advice: str) -> Plan:
        """Return a plan; raise PlanRefusedError or ModelError."""
        ...


class ProposalSink(Protocol):
    """Told how each proposal ended: a closed outcome, step count and wall time."""

    def proposed(self, outcome: str, steps: int, duration_ms: float) -> None:
        """Record one proposal; a failure here never changes the result."""
        ...
