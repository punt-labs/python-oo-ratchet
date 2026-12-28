"""The next steps for the whole goal, as text an agent follows or as one JSON object."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Self

from .refusaltext import advice

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposals import Proposal


class NextView:
    """Renders what ``goal propose`` found for the whole goal."""

    _proposal: Proposal

    def __new__(cls, proposal: Proposal) -> Self:
        """Bind the ``proposal`` whose plan or reason ``lines`` renders."""
        self = super().__new__(cls)
        self._proposal = proposal
        return self

    @property
    def exit_code(self) -> int:
        """Return 0 for next steps or nothing to do, 1 when no plan was possible."""
        return 1 if self._proposal.reason else 0

    def lines(self) -> list[str]:
        """Return the numbered next steps, or the reason there are none."""
        plan = self._proposal.plan
        if self._proposal.outcome == "nothing-to-propose":
            return ["Nothing to propose: no gaps are left to fix."]
        if plan is None:
            reason, outcome = self._proposal.reason, self._proposal.outcome
            return [f"No next steps: {reason} ({outcome}).", *advice(reason)]
        lines = [f"Next steps: {plan.summary}", ""]
        for number, step in enumerate(plan.steps, start=1):
            lines += [
                f"{number}. {step.file}",
                f"   {step.change}",
                f"   Why: {step.why}",
            ]
        return lines

    def json_text(self) -> str:
        """Return ``document`` as one JSON object."""
        return json.dumps(self.document(), sort_keys=True)

    def document(self) -> dict[str, Any]:
        """Return no cause, the outcome, and the plan or null."""
        plan = self._proposal.plan
        steps = [
            {"file": s.file, "change": s.change, "why": s.why}
            for s in (plan.steps if plan else ())
        ]
        body = {"summary": plan.summary, "steps": steps} if plan else None
        return {
            "cause": None,
            "outcome": self._proposal.outcome,
            "reason": self._proposal.reason,
            "plan": body,
        }
