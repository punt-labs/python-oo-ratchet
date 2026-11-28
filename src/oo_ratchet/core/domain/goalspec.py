"""The target a repository declares in ``[tool.oo-ratchet.goal]``."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Self


class GoalConfigError(Exception):
    """``[tool.oo-ratchet.goal]`` is missing or malformed."""


class Mode(Enum):
    """Whether an unmet target only reports (advise) or fails the run (enforce)."""

    ADVISE = "advise"
    ENFORCE = "enforce"

    @classmethod
    def parse(cls, raw: object, where: str) -> Self:
        """Return the mode ``raw`` names, or raise naming ``where``."""
        for mode in cls:
            if raw == mode.value:
                return mode
        msg = f"{where}: mode must be one of {[m.value for m in cls]}, not {raw!r}"
        raise GoalConfigError(msg)


@dataclass(frozen=True, slots=True)
class Target:
    """What "done" means for one check: how many gaps it may have, and its mode."""

    mode: Mode
    allow: int

    @classmethod
    def from_table(cls, name: str, table: object, default: Mode) -> Self:
        """Validate the ``[tool.oo-ratchet.goal.<name>]`` table."""
        where = f"[tool.oo-ratchet.goal.{name}]"
        if not isinstance(table, dict):
            msg = f"{where} must be a table"
            raise GoalConfigError(msg)
        unknown = set(table) - {"mode", "allow"}
        if unknown:
            msg = f"unknown {where} keys: {sorted(unknown)}"
            raise GoalConfigError(msg)
        allow = table.get("allow", 0)
        if isinstance(allow, bool) or not isinstance(allow, int) or allow < 0:
            msg = f"{where}: allow must be an integer of 0 or more, not {allow!r}"
            raise GoalConfigError(msg)
        raw = table.get("mode")
        return cls(default if raw is None else Mode.parse(raw, where), allow)


@dataclass(frozen=True, slots=True)
class GoalSpec:
    """The declared target: one ``Target`` for each check the repository names."""

    layers: Target | None = None
    oo: Target | None = None
    coupling: Target | None = None

    SUPPORTED = frozenset({"layers", "oo", "coupling"})
    PLANNED = frozenset({"design", "design-advisory", "suppressions", "llm"})

    @classmethod
    def from_table(cls, table: dict[str, object]) -> Self:
        """Validate a parsed ``[tool.oo-ratchet.goal]`` table."""
        mode = Mode.parse(table.get("mode", "advise"), "[tool.oo-ratchet.goal]")
        checks = {name: raw for name, raw in table.items() if name != "mode"}
        for name in checks:
            cls._require_supported(name)
        if not checks:
            msg = "no [tool.oo-ratchet.goal.<check>] table: declare a target"
            raise GoalConfigError(msg)
        return cls(
            **{name: Target.from_table(name, raw, mode) for name, raw in checks.items()}
        )

    def declared(self) -> tuple[tuple[str, Target], ...]:
        """Return the declared ``(check, target)`` pairs, in a fixed order."""
        pairs = (
            ("layers", self.layers),
            ("oo", self.oo),
            ("coupling", self.coupling),
        )
        return tuple((name, t) for name, t in pairs if t is not None)

    @classmethod
    def _require_supported(cls, name: str) -> None:
        if name in cls.SUPPORTED:
            return
        why = "is not yet supported" if name in cls.PLANNED else "is unknown"
        msg = f"[tool.oo-ratchet.goal] key {name!r} {why}"
        raise GoalConfigError(msg)
