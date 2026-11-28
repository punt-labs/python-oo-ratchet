"""The target a repository declares in ``[tool.oo-ratchet.goal]``."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import ClassVar, Self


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
    """The declared target. Only the ``layers`` check is supported so far."""

    layers: Target
    DEFAULT_TRADE_CAP: ClassVar[int] = 5
    trade_cap: int = DEFAULT_TRADE_CAP

    SETTINGS = frozenset({"mode", "trade-cap"})
    SUPPORTED = frozenset({"layers"})
    PLANNED = frozenset(
        {"design", "design-advisory", "oo", "coupling", "suppressions", "llm"}
    )

    @classmethod
    def from_table(cls, table: dict[str, object]) -> Self:
        """Validate a parsed ``[tool.oo-ratchet.goal]`` table."""
        mode = Mode.parse(table.get("mode", "advise"), "[tool.oo-ratchet.goal]")
        checks = {name: raw for name, raw in table.items() if name not in cls.SETTINGS}
        for name in checks:
            cls._require_supported(name)
        if "layers" not in checks:
            msg = "no [tool.oo-ratchet.goal.layers] table: declare the layers target"
            raise GoalConfigError(msg)
        return cls(
            layers=Target.from_table("layers", checks["layers"], mode),
            trade_cap=cls._trade_cap(table.get("trade-cap", cls.DEFAULT_TRADE_CAP)),
        )

    @staticmethod
    def _trade_cap(raw: object) -> int:
        if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
            msg = f"[tool.oo-ratchet.goal]: trade-cap must be 0 or more, not {raw!r}"
            raise GoalConfigError(msg)
        return raw

    @classmethod
    def _require_supported(cls, name: str) -> None:
        if name in cls.SUPPORTED:
            return
        why = "is not yet supported" if name in cls.PLANNED else "is unknown"
        msg = f"[tool.oo-ratchet.goal] key {name!r} {why}"
        raise GoalConfigError(msg)
