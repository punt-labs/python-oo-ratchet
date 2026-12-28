"""The smell shortlist, request and verdicts, as text or as parts of a JSON object."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Self

from .refusaltext import advice

if TYPE_CHECKING:
    from oo_ratchet.core.application.smellreview import SmellVerdicts
    from oo_ratchet.core.domain.smell_candidate import Candidate


def _place(candidate: Candidate) -> str:
    where = f"{candidate.path.as_posix()}:{candidate.line}"
    return f"{candidate.smell}: {candidate.symbol} ({where})"


def _fields(candidate: Candidate) -> dict[str, str | int]:
    return {
        "smell": str(candidate.smell),
        "symbol": candidate.symbol,
        "file": candidate.path.as_posix(),
        "line": candidate.line,
    }


class ShortlistView:
    """The places a scan picked, shown without asking any model."""

    _candidates: tuple[Candidate, ...]

    def __new__(cls, candidates: tuple[Candidate, ...]) -> Self:
        """Bind the shortlisted ``candidates``."""
        self = super().__new__(cls)
        self._candidates = candidates
        return self

    def lines(self) -> list[str]:
        """Return one line for each place and why it was picked."""
        head = (
            f"Shortlisted for the smell review ({len(self._candidates)}); "
            "nothing was sent:"
        )
        return [head, *(f"- {_place(c)}: {c.hint}" for c in self._candidates)]

    def json_text(self) -> str:
        """Return one JSON object: ``shortlist`` and ``sent``."""
        found = [{**_fields(c), "picked_for": c.hint} for c in self._candidates]
        return json.dumps({"sent": False, "shortlist": found}, sort_keys=True)


class SmellPreview:
    """The smell request a dry run would send, or why there is none."""

    _size: int
    _request: dict[str, Any] | None
    _reason: str

    def __new__(cls, size: int, request: dict[str, Any] | None) -> Self:
        """Bind the prompt ``size`` in bytes and the ``request`` body."""
        self = super().__new__(cls)
        self._size = size
        self._request = request
        self._reason = ""
        return self

    @classmethod
    def refused(cls, reason: str) -> Self:
        """Return the preview of a request that cannot be made."""
        self = cls(0, None)
        self._reason = reason
        return self

    @property
    def exit_code(self) -> int:
        """Return 1 when the request cannot be made."""
        return 1 if self._reason else 0

    def lines(self) -> list[str]:
        """Return the byte count and the request body, or the reason."""
        if self._request is None:
            return [f"No smell review: {self._reason}."]
        head = f"The smell request that would be sent ({self._size} prompt bytes):"
        return [head, json.dumps(self._request, indent=2, sort_keys=True)]

    def document(self) -> dict[str, Any]:
        """Return the size and the request, and the reason when there is none."""
        return {
            "prompt_bytes": self._size,
            "request": self._request,
            "reason": self._reason,
        }


class SmellView:
    """The model's verdicts on the shortlist."""

    _verdicts: SmellVerdicts

    def __new__(cls, verdicts: SmellVerdicts) -> Self:
        """Bind the ``verdicts`` to render."""
        self = super().__new__(cls)
        self._verdicts = verdicts
        return self

    @property
    def exit_code(self) -> int:
        """Return 0 for a judgement, 1 when the advisor gave none."""
        return 0 if self._verdicts.outcome == "judged" else 1

    def lines(self) -> list[str]:
        """Return each smell with its reason and change, or why there is none."""
        found = self._verdicts
        if found.outcome != "judged":
            reason = f"No smell review: {found.reason} ({found.outcome})."
            return [reason, *advice(found.reason)]
        counts = f"{len(found.findings)} of {found.judged} shortlisted places"
        lines = [f"Code smells ({counts}; the model's judgement, not checked):"]
        for number, finding in enumerate(found.findings, start=1):
            lines += [
                f"{number}. {_place(finding.candidate)}",
                f"   Reason: {finding.reason}",
                f"   Change: {finding.change}",
            ]
        if found.left_out:
            lines.append(f"[{found.left_out} place(s) left out to fit the limit]")
        return lines

    def document(self) -> dict[str, Any]:
        """Return the outcome, the counts and the findings."""
        found = self._verdicts
        return {
            "outcome": found.outcome,
            "reason": found.reason,
            "judged": found.judged,
            "left_out": found.left_out,
            "findings": [
                {**_fields(f.candidate), "reason": f.reason, "change": f.change}
                for f in found.findings
            ],
        }
