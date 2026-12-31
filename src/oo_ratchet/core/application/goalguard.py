"""Detect a goal that was loosened since the merge base, so an edit cannot hide."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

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
    """The merge base a goal was compared with, and how the goal loosened.

    A ``strict`` guard fails the run on a loosening; otherwise it only warns.
    Without a base (an empty ``base``) nothing was compared and nothing loosened.
    """

    base: str = ""
    changes: tuple[TargetChange, ...] = ()
    strict: bool = False

    @property
    def short(self) -> str:
        """Return the abbreviated merge-base commit."""
        return self.base[:SHORT]

    @property
    def refuses(self) -> bool:
        """Return whether the loosening fails the run."""
        return self.strict and bool(self.changes)

    def exit_code(self, code: int) -> int:
        """Return the exit code of a run that would have exited with ``code``."""
        return 1 if self.refuses else code

    def report(self) -> list[str]:
        """Return one ``WARNING`` line for each kind of change, and the refusal."""
        warnings = [
            f"WARNING: target changed since {self.short}: {c.kind}: {c.detail}"
            for c in self.changes
        ]
        if not self.refuses:
            return warnings
        refusal = (
            f"FAILED: the goal loosened since {self.short} (--fail-on-loosened): "
            "restore the target in pyproject.toml"
        )
        return [*warnings, refusal]


class BaseGoals(Protocol):
    """Reads the goal declared at the merge base of a ref and HEAD."""

    def at(self, ref: str) -> tuple[str, GoalSpec | None]:
        """Return the merge-base commit and its goal; ``None`` when it declared none.

        Raises when the ref names no commit, has no merge base with HEAD, or
        the commit's goal tables cannot be read.
        """
        ...


def guard_goal(
    bases: BaseGoals, ref: str, now: GoalSpec, *, strict: bool = False
) -> Guarded:
    """Compare the goal at the merge base of ``ref`` with ``now``, the work tree's.

    Return how ``now`` loosened the goal ``bases`` reads at the merge base.
    Loosened means an allowance rose, a target was removed, an enforced
    target became advisory, a design target stopped counting a rule, an
    ``accept`` list gained a pair, a ``reviewed`` list gained a finding, or the
    trade cap rose. Tightening says nothing.
    A base that declared no goal has no target to loosen. A ``strict`` guard
    fails the run on a loosening.
    """
    sha, before = bases.at(ref)
    if before is None:
        return Guarded(sha, strict=strict)
    return Guarded(sha, _changes(before, now), strict)


def _changes(before: GoalSpec, now: GoalSpec) -> tuple[TargetChange, ...]:
    old, new = dict(before.targets()), dict(now.targets())
    found = (
        ("allow rose", _rose(old, new)),
        ("target removed", [name for name in old if name not in new]),
        ("enforce became advise", _softened(old, new)),
        ("rules narrowed", _narrowed(old, new)),
        ("accepts widened", _widened(old, new)),
        ("reviewed grew", _left(old, new)),
        ("trade-cap rose", _cap(before, now)),
    )
    return tuple(TargetChange(kind, ", ".join(v)) for kind, v in found if v)


def _rose(old: dict[str, Target], new: dict[str, Target]) -> list[str]:
    """Return ``check before -> after`` for each allowance that went up."""
    return [
        f"{name} {t.allow} -> {new[name].allow}"
        for name, t in old.items()
        if name in new and new[name].allow > t.allow
    ]


def _softened(old: dict[str, Target], new: dict[str, Target]) -> list[str]:
    """Return the checks that were enforced and no longer are."""
    return [
        name
        for name, t in old.items()
        if name in new and t.mode.enforces and not new[name].mode.enforces
    ]


def _narrowed(old: dict[str, Target], new: dict[str, Target]) -> list[str]:
    """Return ``check (rules)`` for each check that stopped counting a rule.

    A ``layers`` target takes the layer rules from ``design``, where they are
    still counted, but only when it is at least as strict as the target they
    left: enforced if that was, and no higher an allowance.
    """
    return [
        f"{name} ({', '.join(sorted(gone))})"
        for name, t in old.items()
        if name in new and (gone := t.rules - new[name].rules - _moved(t, new))
    ]


def _widened(old: dict[str, Target], new: dict[str, Target]) -> list[str]:
    """Return ``check (pattern rule)`` for each pair newly accepted as not debt."""
    return [
        f"{name} ({pattern} {rule})"
        for name, t in new.items()
        if name in old
        for pattern, rule in sorted(t.accept - old[name].accept)
    ]


def _left(old: dict[str, Target], new: dict[str, Target]) -> list[str]:
    """Return ``check (rule path:symbol)`` for each finding newly left uncounted."""
    return [
        f"{name} ({record})"
        for name, t in new.items()
        if name in old
        for record in t.reviewed.added_since(old[name].reviewed)
    ]


def _moved(old: Target, new: dict[str, Target]) -> frozenset[str]:
    """Return the layer rules a ``layers`` target holds as strictly as ``old``."""
    layers = new.get("layers")
    if layers is None:
        return frozenset()
    strict = (layers.mode.enforces or not old.mode.enforces) and (
        layers.allow <= old.allow
    )
    return DesignTargets.LAYER_RULES if strict else frozenset()


def _cap(before: GoalSpec, now: GoalSpec) -> list[str]:
    """Return ``before -> after`` when the trade cap went up."""
    if now.trade_cap <= before.trade_cap:
        return []
    return [f"{before.trade_cap} -> {now.trade_cap}"]
