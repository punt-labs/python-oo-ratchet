"""The questions a gate's first adoption turns on."""

from __future__ import annotations

from typing import Protocol


class Refs(Protocol):
    """What names a commit."""

    def resolve(self, ref: str | None) -> str | None:
        """Return the commit a ref names, ``None`` if it names none."""
        ...


class Adoption(Protocol):
    """Whether a commit already had the gate adopted."""

    def adopted_at(self, ref: str) -> bool:
        """Return whether the gate's recorded state exists at ``ref``."""
        ...


class Presence(Protocol):
    """Whether an in-tree baseline exists."""

    def exists(self) -> bool:
        """Return whether a baseline is present."""
        ...
