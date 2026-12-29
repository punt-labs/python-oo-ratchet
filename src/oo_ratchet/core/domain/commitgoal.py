"""The goal one commit of a session is measured against."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Self

from .goalspec import DesignTargets, GoalSpec, Target


@dataclass(frozen=True, slots=True)
class CommitGoal:
    """The targets to measure a commit with, and the checks it declared none for.

    A summary reports the checks ``HEAD`` declares. Each is read from the
    commit's own table; where the commit holds none, ``HEAD``'s table says
    what to count, and the check is ``undeclared``: that commit set no
    allowance for it. A rule that both design checks would count stays with
    the one the commit itself declared. The layer rules go to ``layers``
    whenever ``HEAD`` declares it, even from a commit's own
    design table, so each finding is counted once and the split holds for the
    whole session.
    """

    spec: GoalSpec
    undeclared: frozenset[str]

    @classmethod
    def of(cls, head: GoalSpec, there: GoalSpec | None) -> Self:
        """Return the goal of a commit declaring ``there``, reported as ``head``."""
        own = {} if there is None else dict(there.targets())
        chosen = {
            name: own[name] if name in own else replace(t, borrowed=True)
            for name, t in head.targets()
        }
        counted: frozenset[str] = frozenset()
        if "layers" in chosen:
            counted = frozenset(map(str, DesignTargets.LAYER_RULES))
        design = cls._without(chosen.get("design"), counted)
        advisory = cls._without(chosen.get("design-advisory"), counted)
        if design is not None and advisory is not None:
            if "design" not in own and "design-advisory" in own:
                design = cls._without(design, advisory.rules)
            else:
                advisory = cls._without(advisory, design.rules)
        spec = GoalSpec(
            chosen.get("layers"),
            design,
            advisory,
            chosen.get("oo"),
            chosen.get("coupling"),
            chosen.get("suppressions"),
            trade_cap=head.trade_cap,
        )
        return cls(spec, frozenset(chosen) - frozenset(own))

    @staticmethod
    def _without(target: Target | None, rules: frozenset[str]) -> Target | None:
        """Return ``target`` leaving ``rules`` to the target that counts them."""
        return None if target is None else replace(target, rules=target.rules - rules)
