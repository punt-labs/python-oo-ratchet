"""How a goal moved over a run of commits: each commit's standing and its change."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING

from .causes import Causes

if TYPE_CHECKING:
    from .goalspec import GoalSpec
    from .standings import Standings


@dataclass(frozen=True, slots=True)
class Commit:
    """One commit of the session: its full hash and its subject line."""

    sha: str
    subject: str

    @property
    def short(self) -> str:
        """Return the abbreviated hash."""
        return self.sha[:8]


@dataclass(frozen=True, slots=True)
class Round:
    """Where every target stood after one commit.

    ``undeclared`` names the checks the commit's goal tables set no allowance
    for. ``goal`` is what the commit was measured with. ``as_before`` is this
    tree counted as the commit before counts, held only where the two differ.
    """

    commit: Commit
    standings: Standings
    undeclared: frozenset[str] = frozenset()
    goal: GoalSpec | None = None
    as_before: Standings | None = None

    def allowances(self) -> dict[str, int | None]:
        """Return each check's allowance at this commit, ``None`` when undeclared."""
        return {
            s.check: None if s.check in self.undeclared else s.target.allow
            for s in self.standings.each
        }

    def counts(self) -> dict[str, dict[int, int]]:
        """Return each check's gap count by tier."""
        return {s.check: s.distance.tier_totals() for s in self.standings.each}

    def causes(self) -> dict[str, int]:
        """Return how many gaps each cause holds, by cause id."""
        rings = {m: r for s in self.standings.each for m, r in s.rings.items()}
        gaps = tuple(g for s in self.standings.each for g in s.distance.gaps)
        return {c.id: c.clears for c in Causes(rings).group(gaps)}

    def keyed(self) -> Counter[tuple[tuple[str, str, str, str], int]]:
        """Return each gap's identity and tier, repeats counted."""
        gaps = (g for s in self.standings.each for g in s.distance.gaps)
        return Counter((g.key, g.tier) for g in gaps)


@dataclass(frozen=True, slots=True)
class Movement:
    """What one commit changed: the causes it worked and the gaps it added.

    Both are read from the two trees counted by one set of rules, those of
    ``before``, so a change to a goal table is neither.
    """

    before: Round
    after: Round

    @property
    def compared(self) -> Round:
        """Return the later tree counted as ``before`` counts."""
        same = self.after.as_before
        return self.after if same is None else replace(self.after, standings=same)

    @property
    def cleared(self) -> tuple[str, ...]:
        """Return the causes that hold fewer gaps than before, by id."""
        now, was = self.compared.causes(), self.before.causes()
        return tuple(sorted(c for c, n in was.items() if now.get(c, 0) < n))

    @property
    def added(self) -> dict[int, int]:
        """Return how many gaps the commit added at each tier, new keys only."""
        fresh = self.compared.keyed() - self.before.keyed()
        by_tier: Counter[int] = Counter()
        for (_, tier), count in fresh.items():
            by_tier[tier] += count
        return dict(sorted(by_tier.items()))

    @property
    def recounted(self) -> tuple[str, ...]:
        """Return the checks whose goal table changed what is counted, by name."""
        was = {s.check: s.target.counting for s in self.before.standings.each}
        return tuple(
            s.check
            for s in self.after.standings.each
            if was.get(s.check, s.target.counting) != s.target.counting
        )

    @property
    def traded(self) -> bool:
        """Return whether the commit cleared gaps and added others."""
        return bool(self.cleared) and bool(self.added)


@dataclass(frozen=True, slots=True)
class Summary:
    """The goal at the starting commit and after each later commit."""

    start: Round
    rounds: tuple[Round, ...]

    @property
    def last(self) -> Round:
        """Return the final round, or the start when no commit followed it."""
        return self.rounds[-1] if self.rounds else self.start

    def movements(self) -> tuple[Movement, ...]:
        """Return the change each commit made, in order."""
        steps = (self.start, *self.rounds)
        return tuple(Movement(a, b) for a, b in pairwise(steps))

    def net(self) -> dict[str, dict[int, int]]:
        """Return the change in each check's tier counts, start to last."""
        first, final = self.start.counts(), self.last.counts()
        return {
            check: {t: final.get(check, {}).get(t, 0) - n for t, n in tiers.items()}
            for check, tiers in first.items()
        }
