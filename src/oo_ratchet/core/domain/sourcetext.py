"""What reading a cause's source files returned: excerpts, notes and a count."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SourceFile:
    """One file's excerpt. ``note`` says why the text is short or absent."""

    path: str
    text: str
    note: str = ""

    def fields(self) -> dict[str, str]:
        """Return the excerpt as named strings; the note only when there is one."""
        named = {"file": self.path, "text": self.text}
        return {**named, "note": self.note} if self.note else named


@dataclass(frozen=True, slots=True)
class SourceRead:
    """The excerpts read, and how many named files were excluded (never named)."""

    files: tuple[SourceFile, ...] = ()
    excluded: int = 0
