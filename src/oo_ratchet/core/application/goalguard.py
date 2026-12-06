"""Detect a goal that was loosened since the merge base, so an edit cannot hide."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self

from oo_ratchet.core.domain.goalspec import DesignTargets

if TYPE_CHECKING:
    from oo_ratchet.core.domain.goalspec import GoalSpec, Target

SHORT = 10


@dataclass(frozen=True, slots=True)
class TargetChange:
    """One kind of loosening: a stable ``kind`` and the checks it names."""

    kind: str
    detail: str


@dataclass(frozen=True, slots=True)
class Guarded:
    """The merge base a goal was compared with, and how the goal loosened."""

    base: str
    changes: tuple[TargetChange, ...]

    @property
    def short(self) -> str:
        """Return the abbreviated merge-base commit."""
        return self.base[:SHORT]

    def warnings(self) -> list[str]:
        """Return one ``WARNING`` line for each kind of change."""
        return [
            f"WARNING: target changed since {self.short}: {c.kind}: {c.detail}"
            for c in self.changes
        ]


class BaseGoals(Protocol):
    """Reads the goal declared at the merge base of a ref and HEAD."""

    def at(self, ref: str) -> tuple[str, GoalSpec | None]:
        """Return the merge-base commit and its goal; ``None`` when it declared none.

        Raises when the ref names no commit, has no merge base with HEAD, or
        the commit's goal tables cannot be read.
        """
        ...


class GoalGuard:
    """Compare the goal at the merge base with the one in the work tree.

    Loosened means an allowance rose, a target was removed, an enforced
    target became advisory, a design target stopped counting a rule, an
    ``accept`` list gained a pair, or the trade cap rose. Tightening says nothing.
    A base that declared no goal has no target to loosen. The guard reports;
    it never decides an exit code.
    """

    _bases: BaseGoals

    def __new__(cls, bases: BaseGoals) -> Self:
        """Build a guard that reads the base goal through ``bases``."""
        self = super().__new__(cls)
        self._bases = bases
        return self

    def check(self, ref: str, now: GoalSpec) -> Guarded:
        """Return how ``now`` loosened the goal at the merge base of ``ref``."""
        sha, before = self._bases.at(ref)
        if before is None:
            return Guarded(sha, ())
        return Guarded(sha, self._changes(before, now))

    @staticmethod
    def _changes(before: GoalSpec, now: GoalSpec) -> tuple[TargetChange, ...]:
        old, new = dict(before.targets()), dict(now.targets())
        found = (
            ("allow rose", GoalGuard._rose(old, new)),
            ("target removed", [name for name in old if name not in new]),
            ("enforce became advise", GoalGuard._softened(old, new)),
            ("rules narrowed", GoalGuard._narrowed(old, new)),
            ("accepts widened", GoalGuard._widened(old, new)),
            ("trade-cap rose", GoalGuard._cap(before, now)),
        )
        return tuple(TargetChange(kind, ", ".join(v)) for kind, v in found if v)

    @staticmethod
    def _rose(old: dict[str, Target], new: dict[str, Target]) -> list[str]:
        """Return ``check before -> after`` for each allowance that went up."""
        return [
            f"{name} {t.allow} -> {new[name].allow}"
            for name, t in old.items()
            if name in new and new[name].allow > t.allow
        ]

    @staticmethod
    def _softened(old: dict[str, Target], new: dict[str, Target]) -> list[str]:
        """Return the checks that were enforced and no longer are."""
        return [
            name
            for name, t in old.items()
            if name in new and t.mode.enforces and not new[name].mode.enforces
        ]

    @staticmethod
    def _narrowed(old: dict[str, Target], new: dict[str, Target]) -> list[str]:
        """Return ``check (rules)`` for each check that stopped counting a rule.

        A ``layers`` target takes the layer rules from ``design``, where they are
        still counted, but only when it is at least as strict as the target they
        left: enforced if that was, and no higher an allowance.
        """
        return [
            f"{name} ({', '.join(sorted(gone))})"
            for name, t in old.items()
            if name in new
            and (gone := t.rules - new[name].rules - GoalGuard._moved(t, new))
        ]

    @staticmethod
    def _widened(old: dict[str, Target], new: dict[str, Target]) -> list[str]:
        """Return ``check (pattern rule)`` for each pair newly accepted as not debt."""
        return [
            f"{name} ({pattern} {rule})"
            for name, t in new.items()
            if name in old
            for pattern, rule in sorted(t.accept - old[name].accept)
        ]

    @staticmethod
    def _moved(old: Target, new: dict[str, Target]) -> frozenset[str]:
        """Return the layer rules a ``layers`` target holds as strictly as ``old``."""
        layers = new.get("layers")
        if layers is None:
            return frozenset()
        strict = (layers.mode.enforces or not old.mode.enforces) and (
            layers.allow <= old.allow
        )
        return DesignTargets.LAYER_RULES if strict else frozenset()

    @staticmethod
    def _cap(before: GoalSpec, now: GoalSpec) -> list[str]:
        """Return ``before -> after`` when the trade cap went up."""
        if now.trade_cap <= before.trade_cap:
            return []
        return [f"{before.trade_cap} -> {now.trade_cap}"]
