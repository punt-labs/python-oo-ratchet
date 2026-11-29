"""A proposal as the text an agent follows, or as one JSON object."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposals import Proposal


class PlanView:
    """Renders the proposal for one cause: a numbered list, or JSON."""

    _cause: str
    _proposal: Proposal

    def __new__(cls, cause: str, proposal: Proposal) -> Self:
        self = super().__new__(cls)
        self._cause = cause
        self._proposal = proposal
        return self

    @property
    def exit_code(self) -> int:
        """Return 0 for a plan, 1 when the advisor gave none."""
        return 0 if self._proposal.plan else 1

    def lines(self) -> list[str]:
        """Return the numbered plan, or the reason there is none."""
        plan, cause = self._proposal.plan, self._cause
        if plan is None:
            reason, outcome = self._proposal.reason, self._proposal.outcome
            return [f"No plan for cause {cause}: {reason} ({outcome})."]
        lines = [f"Plan for cause {cause}: {plan.summary}", ""]
        for number, step in enumerate(plan.steps, start=1):
            lines += [
                f"{number}. {step.file}",
                f"   {step.change}",
                f"   Why: {step.why}",
            ]
        return lines

    def json_text(self) -> str:
        """Return one JSON object: the cause, the outcome, and the plan or null."""
        plan = self._proposal.plan
        body: dict[str, Any] | None = None
        if plan is not None:
            steps = [
                {"file": s.file, "change": s.change, "why": s.why} for s in plan.steps
            ]
            body = {"summary": plan.summary, "steps": steps}
        document = {
            "cause": self._cause,
            "outcome": self._proposal.outcome,
            "reason": self._proposal.reason,
            "plan": body,
        }
        return json.dumps(document, sort_keys=True)
