"""Gaps grouped into causes: the unit of work, with an id that survives edits."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

from .gaps import Gap
from .goalspec import GoalConfigError


class UnknownCauseError(GoalConfigError):
    """A cause id that is malformed or names a check that is not declared."""


@dataclass(frozen=True, slots=True)
class Cause:
    """The gaps one fix clears together, under one stable id."""

    id: str
    gaps: tuple[Gap, ...]

    @property
    def check(self) -> str:
        """Return the check every gap of the cause belongs to."""
        return self.gaps[0].check

    @property
    def tier(self) -> int:
        """Return the tier of the cause's worst gap (the lowest number)."""
        return min(g.tier for g in self.gaps)

    @property
    def clears(self) -> int:
        """Return how many gaps fixing the cause clears."""
        return len(self.gaps)

    @property
    def modules(self) -> int:
        """Return how many distinct modules the cause touches."""
        return len({g.module for g in self.gaps})


@dataclass(frozen=True, slots=True)
class Causes:
    """The grouping table: which gaps share a cause, given each module's ring.

    ``rings`` maps a module to the layer that claims it. An edge cause is named
    for the ring that imports, so three ``domain`` modules importing one adapter
    module are one cause.
    """

    rings: Mapping[str, str]

    #: The body of a well-formed id, per check; the check name comes first.
    SHAPES: ClassVar[dict[str, re.Pattern[str]]] = {
        "layers": re.compile(r"edge:[^:]+:[^:]+|io:[^:]+|unassigned:[^:]+|layer:[^:]+"),
        "design": re.compile(r"[^:]+:[^:]+"),
        "design-advisory": re.compile(r"[^:]+:[^:]+"),
        "oo": re.compile(r".+"),
        "coupling": re.compile(r".+"),
        "suppressions": re.compile(r".+"),
    }

    def group(self, gaps: tuple[Gap, ...]) -> tuple[Cause, ...]:
        """Return the causes of ``gaps``, ordered by id, gaps in first-seen order."""
        by_id: dict[str, list[Gap]] = {}
        for gap in gaps:
            by_id.setdefault(self.id_of(gap), []).append(gap)
        return tuple(Cause(i, self._ordered(by_id[i])) for i in sorted(by_id))

    @staticmethod
    def _ordered(gaps: list[Gap]) -> tuple[Gap, ...]:
        return tuple(sorted(gaps, key=lambda g: (g.key, g.detail)))

    def module_of(self, cause_id: str) -> str | None:
        """Return the module a layers cause is about, ``None`` when it has none."""
        parts = cause_id.split(":")
        if parts[:2] == ["layers", "edge"]:
            return parts[3]
        return parts[2] if parts[:2] == ["layers", "io"] else None

    def id_of(self, gap: Gap) -> str:
        """Return the id of the cause ``gap`` belongs to."""
        return f"{gap.check}:{self._body(gap)}"

    def check_of(self, cause_id: str) -> str:
        """Return the check ``cause_id`` names, or raise if it is malformed."""
        check, _, body = cause_id.partition(":")
        shape = self.SHAPES.get(check)
        if shape is None or not shape.fullmatch(body):
            msg = f"unknown cause id {cause_id!r}: not the id of any check's cause"
            raise UnknownCauseError(msg)
        return check

    def _body(self, gap: Gap) -> str:
        if gap.check == "layers":
            return self._layers_body(gap)
        if gap.check in ("design", "design-advisory"):
            return self._design_body(gap)
        return gap.module

    def _layers_body(self, gap: Gap) -> str:
        module = gap.module
        if gap.rule == "layer-edge":
            return f"edge:{self._ring(module)}:{gap.symbol}"
        if gap.rule == "io-edge":
            return f"io:{module}"
        if gap.rule == "unmatched-layer":
            return f"layer:{module}"
        if gap.rule in ("unassigned-module", "unresolvable-import"):
            return f"unassigned:{module.rpartition('.')[0] or module}"
        msg = f"no cause is defined for the layers rule {gap.rule!r}"
        raise GoalConfigError(msg)

    def _ring(self, module: str) -> str:
        if module not in self.rings:
            msg = f"no layer claims {module}, so its import edge has no source ring"
            raise GoalConfigError(msg)
        return self.rings[module]

    @staticmethod
    def _design_body(gap: Gap) -> str:
        if gap.rule == "data-clump":
            return f"{gap.rule}:{hashlib.sha256(gap.detail.encode()).hexdigest()[:8]}"
        return f"{gap.rule}:{gap.module}"
