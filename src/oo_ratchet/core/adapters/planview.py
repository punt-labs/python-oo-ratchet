"""A proposal as the text an agent follows, or as one JSON object."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Self

from .refusaltext import advice

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposals import Proposal


class PlanView:
    """Renders the proposal for one cause: a numbered list, or JSON."""

    _cause: str | None
    _proposal: Proposal

    def __new__(cls, cause: str | None, proposal: Proposal) -> Self:
        """Bind the ``proposal`` to render and the ``cause`` its lines name.

        ``cause`` is None when the plan was not asked for one cause.
        """
        self = super().__new__(cls)
        self._cause = cause
        self._proposal = proposal
        return self

    @property
    def exit_code(self) -> int:
        """Return 0 for a plan or nothing to plan, 1 when the advisor gave none."""
        ok = self._proposal.plan or self._proposal.outcome == "nothing-to-propose"
        return 0 if ok else 1

    def lines(self) -> list[str]:
        """Return the numbered plan, or the reason there is none."""
        plan, cause = self._proposal.plan, self._cause
        if self._proposal.outcome == "nothing-to-propose":
            if cause is None:
                return ["Nothing to propose: no gaps are left to fix."]
            return [f"Nothing to propose for cause {cause}: it has no gaps left."]
        if plan is None:
            reason, outcome = self._proposal.reason, self._proposal.outcome
            return [
                f"No plan for cause {cause}: {reason} ({outcome}).",
                *advice(reason),
            ]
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


class PreviewView:
    """The request a dry run would send, as text or as one JSON object."""

    _cause: str
    _size: int
    _request: dict[str, Any]

    def __new__(cls, cause: str, size: int, request: dict[str, Any]) -> Self:
        """Bind the ``cause``, the prompt ``size`` in bytes and the ``request`` body."""
        self = super().__new__(cls)
        self._cause = cause
        self._size = size
        self._request = request
        return self

    def lines(self) -> list[str]:
        """Return the byte count and the request body."""
        head = f"The request that would be sent ({self._size} prompt bytes), not sent:"
        return [head, json.dumps(self._request, indent=2, sort_keys=True)]

    def json_text(self) -> str:
        """Return ``document`` as one JSON object."""
        return json.dumps(self.document(), sort_keys=True)

    def document(self) -> dict[str, Any]:
        """Return the cause, the size, the request and ``sent``."""
        return {
            "cause": self._cause,
            "prompt_bytes": self._size,
            "request": self._request,
            "sent": False,
        }
