"""Whether oo-ratchet is on in one checkout, and which file decided it."""

from __future__ import annotations

from dataclasses import dataclass

from .scope import DISABLED, OPT_OUT, Scope


@dataclass(frozen=True, slots=True)
class EnableState:
    """Which of the four files that decide it are there."""

    project: bool = False
    local: bool = False
    opted_out: bool = False
    local_off: bool = False

    @property
    def on(self) -> bool:
        """Return whether oo-ratchet is on here."""
        marked = self.project or self.local
        return marked and not (self.opted_out or self.local_off)

    @property
    def scope(self) -> Scope | None:
        """Return the scope whose marker is there, the project's first."""
        if self.project:
            return Scope.PROJECT
        return Scope.LOCAL if self.local else None

    @property
    def decided_by(self) -> str | None:
        """Return the file that decided ``on``; ``None`` when there is none."""
        if self.opted_out:
            return OPT_OUT
        if self.local_off:
            return DISABLED
        return None if self.scope is None else self.scope.marker

    def describe(self) -> str:
        """Return the state as one phrase."""
        if self.on and self.scope is not None:
            return f"on ({self.scope.value} scope): {self.decided_by}"
        if self.opted_out:
            return f"off, the project opted out: {OPT_OUT}"
        if self.local_off:
            text = f"off for this checkout: {DISABLED}"
            stays = "; the project's guide still loads from CLAUDE.md"
            return text + stays if self.project else text
        return "off (not enabled)"

    def as_json(self) -> dict[str, object]:
        """Return ``on``, ``scope``, ``opted_out`` and ``decided_by``."""
        return {
            "on": self.on,
            "scope": None if self.scope is None else self.scope.value,
            "opted_out": self.opted_out,
            "decided_by": self.decided_by,
        }
