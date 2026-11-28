"""One unit of work a check says the code still owes."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Gap:
    """A problem one check found, ranked by the tier of the check's rule.

    Tier 0 is a layer or size problem, tier 1 a design smell, tier 2 a file
    metric or suppression. ``detail`` is for people and is never part of what
    makes two gaps the same: that is ``key``.
    """

    check: str
    rule: str
    module: str
    symbol: str
    tier: int
    detail: str

    @property
    def key(self) -> tuple[str, str, str, str]:
        """Return the identity of the gap: check, rule, module and symbol."""
        return (self.check, self.rule, self.module, self.symbol)

    def rank(self) -> tuple[int, tuple[str, str, str, str]]:
        """Return the sort key that puts the most important gaps first."""
        return (self.tier, self.key)
