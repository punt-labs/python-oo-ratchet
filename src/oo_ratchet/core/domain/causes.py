"""Gaps grouped into causes: the unit of work, with an id that survives edits."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .causeids import CauseIds, escape, unescape
from .causeparts import UnknownCauseError as UnknownCauseError
from .causeparts import check_of, module_of, package_named, ring_of
from .gaps import Gap

TIER_WEIGHT = {0: 4, 1: 2, 2: 1}
"""How much a gap's size counts, by tier.

Measured on four packages: with the tier always first, the ten fixes listed
first held 7% of the total problem size of the largest one; with these weights
43%. A forbidden import still counts four times a file measure of its size.
"""


@dataclass(frozen=True, slots=True)
class Cause:
    """The gaps one fix clears together, under one stable id."""

    id: str
    gaps: tuple[Gap, ...]

    @property
    def check(self) -> str:
        """Return the check the cause belongs to.

        The small classes of a package can hold gaps of both design checks.
        They belong to ``design`` when any gap does: it can be enforced.
        """
        return min(g.check for g in self.gaps)

    @property
    def package(self) -> str | None:
        """Return the package whose small classes this is about, else ``None``."""
        return package_named(self.id)

    @property
    def tier(self) -> int:
        """Return the tier of the cause's worst gap (the lowest number)."""
        return min(g.tier for g in self.gaps)

    @property
    def clears(self) -> int:
        """Return how many gaps fixing the cause clears."""
        return len(self.gaps)

    @property
    def size(self) -> float:
        """Return the total size of the cause's gaps: how far over their limits."""
        return sum(g.size for g in self.gaps)

    @property
    def priority(self) -> float:
        """Return the total size, each gap's weighted by its tier."""
        return sum(g.size * TIER_WEIGHT[g.tier] for g in self.gaps)

    @property
    def shown_priority(self) -> float:
        """Return the priority as printed: two decimals, never 0 for a real gap."""
        return max(round(self.priority, 2), 0.01)

    @property
    def shown_size(self) -> float:
        """Return the size as printed: two decimals, never 0 for a real gap."""
        return max(round(self.size, 2), 0.01)

    @property
    def modules(self) -> int:
        """Return how many distinct modules the cause touches."""
        return len({g.module for g in self.gaps})

    def facts(self) -> dict[str, str]:
        """Return what a prompt says about the cause: id, tier, size, where, what."""
        return {
            "id": self.id,
            "tier": str(self.tier),
            "clears": str(self.clears),
            "size": f"{self.shown_size:g}",
            "modules": ", ".join(sorted({g.module for g in self.gaps})),
            "problem": self._problems(),
        }

    def _problems(self) -> str:
        """Describe up to five gaps (rule, symbol, detail) and count the rest."""
        shown = [
            ": ".join(p for p in (g.rule, g.symbol, g.detail) if p)
            for g in self.gaps[:5]
        ]
        more = len(self.gaps) - len(shown)
        return " | ".join(shown) + (f" | (+{more} more)" if more else "")

    def rank_key(self, *, enforced: bool) -> tuple[bool, float, int, int, int, str]:
        """Return the sort key: enforced, priority, tier, most cleared, fewest modules.

        The id comes last, so the order is total. ``enforced`` is whether the
        cause's check is enforced.
        """
        return (
            not enforced,
            -self.priority,
            self.tier,
            -self.clears,
            self.modules,
            self.id,
        )


@dataclass(frozen=True, slots=True)
class Causes:
    """The grouping table: which gaps share a cause, given each module's ring.

    ``rings`` maps a module to the layer that claims it; ``CauseIds`` names each
    gap's cause from it, and ``causeparts`` validates an id and reads one.
    """

    rings: Mapping[str, str]

    @staticmethod
    def escape(part: str) -> str:
        """Return ``part`` with ``%`` and ``:`` encoded, so an id splits on colons."""
        return escape(part)

    @staticmethod
    def unescape(part: str) -> str:
        """Return the text ``escape`` encoded."""
        return unescape(part)

    def group(self, gaps: tuple[Gap, ...]) -> tuple[Cause, ...]:
        """Return the causes of ``gaps``, ordered by id, their largest gaps first."""
        ids = CauseIds(self.rings)
        by_id: dict[str, list[Gap]] = {}
        for gap in gaps:
            by_id.setdefault(ids.id_of(gap), []).append(gap)
        return tuple(Cause(i, self._ordered(by_id[i])) for i in sorted(by_id))

    @staticmethod
    def _ordered(gaps: list[Gap]) -> tuple[Gap, ...]:
        return tuple(sorted(gaps, key=lambda g: (-g.size, g.key, g.detail)))

    def id_of(self, gap: Gap) -> str:
        """Return the id of the cause ``gap`` belongs to."""
        return CauseIds(self.rings).id_of(gap)

    @staticmethod
    def check_of(cause_id: str) -> str:
        """Return the check ``cause_id`` names, or raise if it is malformed."""
        return check_of(cause_id)

    @staticmethod
    def module_of(cause_id: str) -> str | None:
        """Return the module a layers cause is about, ``None`` when it has none."""
        return module_of(cause_id)

    @staticmethod
    def ring_of(cause_id: str) -> str | None:
        """Return the source ring a layers edge cause names, else ``None``."""
        return ring_of(cause_id)
