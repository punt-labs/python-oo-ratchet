"""Whether a gate fails the build (enforce) or only reports (advise)."""

from __future__ import annotations

from enum import Enum
from typing import Self


class ModeError(ValueError):
    """A ``mode`` setting is not one of the two modes."""


class Mode(Enum):
    """How a gate's failing verdict becomes an exit code."""

    ADVISE = "advise"
    ENFORCE = "enforce"

    @classmethod
    def parse(cls, raw: object, where: str) -> Self:
        """Return the mode ``raw`` names; ``where`` locates it in an error."""
        if isinstance(raw, str):
            for mode in cls:
                if mode.value == raw:
                    return mode
        names = " or ".join(f'"{mode.value}"' for mode in cls)
        raise ModeError(f"{where}: mode must be {names}, not {raw!r}")

    def apply(
        self, report: tuple[list[str], int], *, check: bool
    ) -> tuple[list[str], int]:
        """Return ``report`` as this mode reports it: advise never fails a check."""
        lines, code = report
        if self is Mode.ENFORCE or not check or code == 0:
            return report
        return [*lines, f"advise mode: exit 0; enforce mode would exit {code}"], 0
