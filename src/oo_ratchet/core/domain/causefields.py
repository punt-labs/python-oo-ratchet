"""Reading the module and ring a layers cause id names."""

from __future__ import annotations

from .causeids import CauseEscape


class CauseFields:
    """Reads the parts of a layers cause id; it does not validate the id."""

    @staticmethod
    def module_of(cause_id: str) -> str | None:
        """Return the module a layers cause is about, ``None`` when it has none."""
        parts = cause_id.split(":")
        if parts[:2] == ["layers", "edge"]:
            return CauseEscape.unescape(parts[3])
        if parts[:2] == ["layers", "io"]:
            return CauseEscape.unescape(parts[2])
        return None

    @staticmethod
    def ring_of(cause_id: str) -> str | None:
        """Return the source ring a layers edge cause names, else ``None``."""
        parts = cause_id.split(":")
        if parts[:2] == ["layers", "edge"]:
            return CauseEscape.unescape(parts[2])
        return None
