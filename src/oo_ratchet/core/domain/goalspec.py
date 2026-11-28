"""The target a repository declares in ``[tool.oo-ratchet.goal]``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from .mode import Mode, ModeError


class GoalConfigError(Exception):
    """``[tool.oo-ratchet.goal]`` is missing or malformed."""


def parse_mode(raw: object, where: str) -> Mode:
    """Return the mode ``raw`` names, or raise ``GoalConfigError`` naming ``where``."""
    try:
        return Mode.parse(raw, where)
    except ModeError as exc:
        raise GoalConfigError(str(exc)) from exc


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
        return cls(default if raw is None else parse_mode(raw, where), allow)


@dataclass(frozen=True, slots=True)
class GoalSpec:
    """The declared target. Only the ``layers`` check is supported so far."""

    layers: Target

    SUPPORTED = frozenset({"layers"})
    PLANNED = frozenset(
        {"design", "design-advisory", "oo", "coupling", "suppressions", "llm"}
    )

    @classmethod
    def from_table(cls, table: dict[str, object]) -> Self:
        """Validate a parsed ``[tool.oo-ratchet.goal]`` table."""
        mode = parse_mode(table.get("mode", "advise"), "[tool.oo-ratchet.goal]")
        checks = {name: raw for name, raw in table.items() if name != "mode"}
        for name in checks:
            cls._require_supported(name)
        if "layers" not in checks:
            msg = "no [tool.oo-ratchet.goal.layers] table: declare the layers target"
            raise GoalConfigError(msg)
        return cls(layers=Target.from_table("layers", checks["layers"], mode))

    @classmethod
    def _require_supported(cls, name: str) -> None:
        if name in cls.SUPPORTED:
            return
        why = "is not yet supported" if name in cls.PLANNED else "is unknown"
        msg = f"[tool.oo-ratchet.goal] key {name!r} {why}"
        raise GoalConfigError(msg)
