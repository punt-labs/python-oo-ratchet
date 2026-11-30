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

    @property
    def advises(self) -> bool:
        """Return whether a measured failure is reported but does not fail the run."""
        return self.value == Mode.ADVISE.value

    @property
    def enforces(self) -> bool:
        """Return whether a failing verdict fails the run."""
        return self.value == Mode.ENFORCE.value
