"""Stable, unweighted design debt identities and tier differences."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from typing import ClassVar, Self

from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.smallclasses import MOVES


@dataclass(frozen=True, order=True, slots=True)
class DesignKey:
    """A finding identity, independent of line number and diagnostic detail."""

    rule: str
    module: str
    symbol: str


def _worst_each(added: list[DesignKey]) -> tuple[DesignKey, ...]:
    """Return ``added`` with one small-class rule per class, the first of ``MOVES``."""
    order = list(MOVES)
    first: dict[tuple[str, str], int] = {}
    for key in added:
        if key.rule in MOVES:
            place = order.index(key.rule)
            owner = (key.module, key.symbol)
            first[owner] = min(first.get(owner, place), place)
    return tuple(
        k
        for k in added
        if k.rule not in MOVES or order.index(k.rule) == first[k.module, k.symbol]
    )


class KeyChanges:
    """Compare finding multiplicities, matching no renamed module but one.

    A misplaced class is still the same one when its module got a new name.
    """

    TIER0: ClassVar[frozenset[str]] = Rules.TIER0
    _added: tuple[DesignKey, ...]
    _removed: tuple[DesignKey, ...]

    def __new__(
        cls,
        base: tuple[DesignKey, ...],
        current: tuple[DesignKey, ...],
        classes: frozenset[tuple[str, str]],
    ) -> Self:
        """Compare the finding keys of the base and current trees as multisets.

        ``classes`` holds the module and name of every class of the base tree.
        One of them that is misplaced now was not added by the change: its user
        got room for it, or another user went away. Nor was a class that was
        misplaced in a module the change renamed. A class the change makes worse
        by several small-class rules is added once, by the rule reported first.
        """
        self = super().__new__(cls)
        before, after = Counter(base), Counter(current)
        self._removed = tuple(sorted((before - after).elements()))
        left = {k.symbol for k in self._removed if k.rule == Rules.MISPLACED_CLASS}
        self._added = _worst_each(
            [
                k
                for k in sorted((after - before).elements())
                if k.rule != Rules.MISPLACED_CLASS
                or not ((k.module, k.symbol) in classes or k.symbol in left)
            ]
        )
        return self

    def added(self, tier: int) -> tuple[DesignKey, ...]:
        """Return added keys of the requested design tier."""
        return tuple(k for k in self._added if (k.rule in self.TIER0) == (tier == 0))

    def removed(self, tier: int) -> tuple[DesignKey, ...]:
        """Return removed keys of the requested design tier."""
        return tuple(k for k in self._removed if (k.rule in self.TIER0) == (tier == 0))

    def mapping(self, tier: int) -> dict[str, list[dict[str, str]]]:
        """Return sorted JSON-ready added and removed identities."""
        return {
            "added": [asdict(k) for k in self.added(tier)],
            "removed": [asdict(k) for k in self.removed(tier)],
        }
