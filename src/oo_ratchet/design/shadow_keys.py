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

    def renamed(self, moves: Moves, target: str) -> DesignKey:
        """Return this key as it reads after the renames of ``moves``.

        ``target`` is the module the symbol names, in full or by its last part,
        else empty. Such a symbol is renamed with its module.
        """
        symbol, new = self.symbol, moves.name(target)
        if symbol == target:
            symbol = new
        elif symbol == target.rpartition(".")[2]:
            symbol = new.rpartition(".")[2]
        return DesignKey(self.rule, moves.name(self.module), symbol)


@dataclass(frozen=True, slots=True)
class Moves:
    """The modules of the files git renamed, old name to new name.

    ``only_renamed`` says the base was scanned in another directory, where a
    module of an unrenamed file is not the module of that name now.
    """

    names: dict[str, str]
    only_renamed: bool = False

    def carries(self, module: str) -> bool:
        """Return whether the base ``module`` is compared with the current scan."""
        return not self.only_renamed or module in self.names

    def new_names(self) -> set[str]:
        """Return the names a module has only since its rename."""
        return {new for old, new in self.names.items() if new != old}

    def name(self, module: str) -> str:
        """Return the name ``module`` has after the renames."""
        return self.names.get(module, module)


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
    """Compare finding multiplicities, a renamed module under its new name."""

    TIER0: ClassVar[frozenset[str]] = Rules.TIER0
    _added: tuple[DesignKey, ...]
    _removed: tuple[DesignKey, ...]

    def __new__(
        cls,
        base: tuple[tuple[DesignKey, DesignKey], ...],
        current: tuple[DesignKey, ...],
        classes: frozenset[tuple[str, str]],
    ) -> Self:
        """Compare the finding keys of the base and current trees as multisets.

        Each of ``base`` is a key as it reads after the renames, which is
        compared, and as it read at the base, which is reported when removed.
        ``classes`` holds the module and name, in the current tree, of every
        class of the base tree. One of them that is misplaced now was not added
        by the change: its user got room for it, or another user went away. A
        class the change makes worse by several small-class rules is added once,
        by the rule reported first.
        """
        self = super().__new__(cls)
        unmatched = Counter(current)
        removed: list[DesignKey] = []
        for carried, at_base in base:
            if unmatched[carried]:
                unmatched[carried] -= 1
            else:
                removed.append(at_base)
        self._removed = tuple(sorted(removed))
        self._added = _worst_each(
            [
                k
                for k in sorted(unmatched.elements())
                if k.rule != Rules.MISPLACED_CLASS
                or (k.module, k.symbol) not in classes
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
