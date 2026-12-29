"""Render a goal summary as the text an agent reads, or as one JSON object."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Self

if TYPE_CHECKING:
    from oo_ratchet.core.domain.distance import Standing
    from oo_ratchet.core.domain.rounds import Movement, Round, Summary


class SummaryView:
    """The summary of a session: counts after each commit, causes, net, trades."""

    _summary: Summary

    def __new__(cls, summary: Summary) -> Self:
        """Bind the ``summary`` whose rounds ``lines`` and ``json_text`` report."""
        self = super().__new__(cls)
        self._summary = summary
        return self

    def json_text(self) -> str:
        """Return the summary as one JSON object with sorted keys."""
        s = self._summary
        document: dict[str, Any] = {
            "version": 1,
            "met": s.last.standings.met,
            "start": self._round(s.start),
            "commits": [self._commit(m) for m in s.movements()],
            "targets": self._targets(),
            "net": self._net_counts(),
        }
        return json.dumps(document, sort_keys=True)

    def _targets(self) -> list[dict[str, Any]]:
        return [self._target(t) for t in self._summary.last.standings.each]

    def _net_counts(self) -> dict[str, dict[str, int]]:
        net = self._summary.net()
        return {c: {str(t): d for t, d in n.items()} for c, n in net.items()}

    @staticmethod
    def _target(t: Standing) -> dict[str, Any]:
        return {"check": t.check, "allow": t.target.allow, "count": t.distance.count}

    def lines(self) -> list[str]:
        """Return the report lines."""
        s = self._summary
        n = len(s.rounds)
        noun = "commit" if n == 1 else "commits"
        out = [
            f"Session summary: {n} {noun} since {s.start.commit.short}.",
            "",
            f"Start {s.start.commit.short}: {s.start.commit.subject}",
            *self._counts(s.start),
        ]
        for number, move in enumerate(s.movements(), 1):
            out += ["", *self._step(number, move)]
        out += ["", *self._net(), "", self._verdict()]
        return out

    def _step(self, number: int, move: Movement) -> list[str]:
        commit = move.after.commit
        worked = ", ".join(move.cleared) or "none derivable"
        out = [
            f"{number}. {commit.short}: {commit.subject}",
            f"   cause worked: {worked}",
            *self._counts(move.after),
        ]
        if move.recounted:
            out.append(
                "   the goal table changed what is counted: "
                f"{', '.join(move.recounted)}; that count change is not all code."
            )
        if move.traded:
            out.append(f"   TRADE: cleared {worked}; added {self._added(move)}.")
        elif move.added:
            out.append(f"   added gaps without clearing a cause: {self._added(move)}.")
        return out

    @staticmethod
    def _added(move: Movement) -> str:
        return ", ".join(f"{n} at tier {t}" for t, n in move.added.items())

    @staticmethod
    def _counts(after: Round) -> list[str]:
        out: list[str] = []
        allowances = after.allowances()
        for s in after.standings.each:
            tiers = ", ".join(
                f"tier {t}: {n}" for t, n in s.distance.tier_totals().items()
            )
            allow = (
                "no allowance declared at this commit"
                if allowances[s.check] is None
                else f"{allowances[s.check]} allowed"
            )
            out.append(f"   {s.check}: {s.distance.count} gaps ({tiers}); {allow}")
        return out

    def _net(self) -> list[str]:
        out = ["Net change, start to last commit:"]
        for check, tiers in self._summary.net().items():
            moved = ", ".join(f"tier {t}: {d:+d}" for t, d in tiers.items())
            out.append(f"   {check}: {moved}")
        return out

    def _verdict(self) -> str:
        standings = self._summary.last.standings
        if standings.met:
            return "At the last commit the goal is met."
        noun = "gap remains" if standings.excess == 1 else "gaps remain"
        return f"At the last commit the goal is NOT MET: {standings.excess} {noun}."

    def _commit(self, move: Movement) -> dict[str, Any]:
        return {
            **self._round(move.after),
            "causes_cleared": list(move.cleared),
            "added": {str(t): n for t, n in move.added.items()},
            "traded": move.traded,
            "recounted": list(move.recounted),
        }

    @staticmethod
    def _round(r: Round) -> dict[str, Any]:
        return {
            "sha": r.commit.sha,
            "subject": r.commit.subject,
            "allow": r.allowances(),
            "counts": {
                c: {str(t): n for t, n in tiers.items()}
                for c, tiers in r.counts().items()
            },
        }
