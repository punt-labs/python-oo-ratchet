"""Gaps grouped into causes: the unit of work, with an id that survives edits."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

from .findings import Rules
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

    def facts(self) -> dict[str, str]:
        """Return what a prompt says about the cause: id, tier, size, where, what."""
        return {
            "id": self.id,
            "tier": str(self.tier),
            "clears": str(self.clears),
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

    def rank_key(self, *, enforced: bool) -> tuple[bool, int, int, int, str]:
        """Return the sort key: enforced, tier, most cleared, fewest modules, id.

        ``enforced`` is whether the cause's check is enforced.
        """
        return (not enforced, self.tier, -self.clears, self.modules, self.id)


@dataclass(frozen=True, slots=True)
class Causes:
    """The grouping table: which gaps share a cause, given each module's ring.

    ``rings`` maps a module to the layer that claims it. An edge cause is named
    for the ring that imports, so three ``domain`` modules importing one adapter
    module are one cause.
    """

    rings: Mapping[str, str]

    #: The body of a well-formed id, per check; the check name comes first.
    #: Every part is escaped (``escape``), so a colon is always a separator.
    SHAPES: ClassVar[dict[str, re.Pattern[str]]] = {
        "layers": re.compile(r"edge:[^:]+:[^:]+|io:[^:]+|unassigned:[^:]+|layer:[^:]+"),
        "design": re.compile(r"[a-z-]+:[^:]+"),
        "design-advisory": re.compile(r"[a-z-]+:[^:]+"),
        "oo": re.compile(r"[^:]+"),
        "coupling": re.compile(r"[^:]+"),
        "suppressions": re.compile(r"[^:]+"),
    }
    RULES: ClassVar[frozenset[str]] = frozenset(str(r) for r in Rules)
    RAW_PERCENT: ClassVar[re.Pattern[str]] = re.compile(r"%(?!25|3A)")
    CLUMP: ClassVar[re.Pattern[str]] = re.compile(r"[0-9a-f]{8}")
    #: The id prefix of each layers rule whose cause is named for one module.
    LAYER_PREFIXES: ClassVar[dict[str, str]] = {
        "io-edge": "io",
        "unmatched-layer": "layer",
        "unassigned-module": "unassigned",
        "unresolvable-import": "unassigned",
    }
    #: The layers rules whose cause is named for the module's package.
    PACKAGE_RULES: ClassVar[frozenset[str]] = frozenset(
        ("unassigned-module", "unresolvable-import")
    )

    @staticmethod
    def escape(part: str) -> str:
        """Return ``part`` with ``%`` and ``:`` encoded, so an id splits on colons."""
        return part.replace("%", "%25").replace(":", "%3A")

    @staticmethod
    def unescape(part: str) -> str:
        """Return the text ``escape`` encoded."""
        return part.replace("%3A", ":").replace("%25", "%")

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
            return self.unescape(parts[3])
        return self.unescape(parts[2]) if parts[:2] == ["layers", "io"] else None

    def ring_of(self, cause_id: str) -> str | None:
        """Return the source ring a layers edge cause names, else ``None``."""
        parts = cause_id.split(":")
        if parts[:2] == ["layers", "edge"]:
            return self.unescape(parts[2])
        return None

    def id_of(self, gap: Gap) -> str:
        """Return the id of the cause ``gap`` belongs to."""
        return f"{gap.check}:{self._body(gap)}"

    def check_of(self, cause_id: str) -> str:
        """Return the check ``cause_id`` names, or raise if it is malformed."""
        check, _, body = cause_id.partition(":")
        shape = self.SHAPES.get(check)
        if (
            shape is None
            or not shape.fullmatch(body)
            or not self._canonical(check, body)
        ):
            msg = f"unknown cause id {cause_id!r}: not the id of any check's cause"
            raise UnknownCauseError(msg)
        return check

    def _canonical(self, check: str, body: str) -> bool:
        """Return whether ``body`` is in the escaped form ``id_of`` prints.

        A ``%`` that is not part of ``%25`` or ``%3A`` is raw text ``escape``
        would have encoded, so the id could never have been printed.
        """
        return self.RAW_PERCENT.search(body) is None and self._known(check, body)

    def _known(self, check: str, body: str) -> bool:
        """Return whether a design id names a rule a design scan can report."""
        if check not in ("design", "design-advisory"):
            return True
        rule, _, rest = body.partition(":")
        if rule == "data-clump":
            return self.CLUMP.fullmatch(rest) is not None
        return rule in self.RULES

    def _body(self, gap: Gap) -> str:
        if gap.check == "layers":
            return self._layers_body(gap)
        if gap.check in ("design", "design-advisory"):
            return self._design_body(gap)
        return self.escape(gap.module)

    def _layers_body(self, gap: Gap) -> str:
        module = gap.module
        if gap.rule == "layer-edge":
            ring, target = self._ring(module), self.escape(gap.symbol)
            return f"edge:{self.escape(ring)}:{target}"
        prefix = self.LAYER_PREFIXES.get(gap.rule)
        if prefix is None:
            msg = f"no cause is defined for the layers rule {gap.rule!r}"
            raise GoalConfigError(msg)
        if gap.rule in self.PACKAGE_RULES:
            module = module.rpartition(".")[0] or module
        return f"{prefix}:{self.escape(module)}"

    def _ring(self, module: str) -> str:
        if module not in self.rings:
            msg = f"no layer claims {module}, so its import edge has no source ring"
            raise GoalConfigError(msg)
        return self.rings[module]

    def _design_body(self, gap: Gap) -> str:
        if gap.rule == "data-clump":
            return f"{gap.rule}:{hashlib.sha256(gap.detail.encode()).hexdigest()[:8]}"
        return f"{gap.rule}:{self.escape(gap.module)}"
