"""One unit of work a check says the code still owes."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from .smallclasses import MOVES, NAME, package_of


@dataclass(frozen=True, slots=True)
class Gap:
    """A problem one check found, ranked by the tier of the check's rule.

    Tier 0 is a layer or size problem, tier 1 a design smell, tier 2 a file
    metric or suppression. ``detail`` is for people and is never part of what
    makes two gaps the same: that is ``key``. The one exception is how design
    gaps group into a cause (``design_key``): a data clump is the set of names
    it shares, which only ``detail`` holds. ``size`` is how far over its limit
    the problem is, as a share of the limit; a problem with no limit is 1.
    ``package`` is set by a check that knows it: the key of a package's
    ``__init__`` reads like a module of the package above.
    """

    check: str
    rule: str
    module: str
    symbol: str
    tier: int
    detail: str
    size: float = 1.0
    package: str = ""

    @property
    def key(self) -> tuple[str, str, str, str]:
        """Return the identity of the gap: check, rule, module and symbol."""
        return (self.check, self.rule, self.module, self.symbol)

    def rank(self) -> tuple[int, tuple[str, str, str, str]]:
        """Return the sort key that puts the most important gaps first."""
        return (self.tier, self.key)

    def design_key(self) -> tuple[str, str]:
        """Return the rule and what design gaps of one cause share, unescaped.

        A data clump is named for the first eight hex digits of the SHA-256 of
        its shared names, so one clump in several modules is one cause. The
        names are the detail up to a ``;``: what follows names the class that
        holds them, and a clump keeps its id when such a class appears. The
        rules of small classes share one name and are named for the package.
        Every other rule is named for its module.
        """
        if self.rule in MOVES:
            return (NAME, self.package or package_of(self.module))
        names = self.detail.partition(";")[0]
        clump = hashlib.sha256(names.encode()).hexdigest()[:8]
        return (self.rule, {"data-clump": clump}.get(self.rule, self.module))
