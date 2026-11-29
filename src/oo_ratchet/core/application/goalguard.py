"""Detect a goal that was loosened since the merge base, so an edit cannot hide."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self

if TYPE_CHECKING:
    from oo_ratchet.core.domain.goalspec import GoalSpec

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
    target became advisory, or the trade cap rose. Tightening says nothing.
    A base that declared no goal has no target to loosen. The guard reports;
    it never decides an exit code.
    """

    _bases: BaseGoals

    def __new__(cls, bases: BaseGoals) -> Self:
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
        old = dict(before.targets())
        new = dict(now.targets())
        rose = [
            f"{n} {t.allow} -> {new[n].allow}"
            for n, t in old.items()
            if n in new and new[n].allow > t.allow
        ]
        gone = [n for n in old if n not in new]
        soft = [
            n
            for n, t in old.items()
            if n in new and t.mode.enforces and not new[n].mode.enforces
        ]
        found = (
            ("allow rose", rose),
            ("target removed", gone),
            ("enforce became advise", soft),
            (
                "trade-cap rose",
                [f"{before.trade_cap} -> {now.trade_cap}"]
                if now.trade_cap > before.trade_cap
                else [],
            ),
        )
        return tuple(TargetChange(k, ", ".join(v)) for k, v in found if v)
