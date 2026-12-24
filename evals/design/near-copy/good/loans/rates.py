"""Library-loan design evaluation fixture."""

from __future__ import annotations

_RATES = {
    "novel": 2,
    "atlas": 3,
    "film": 4,
    "album": 3,
    "ebook": 1,
    "audio": 2,
}


def rate_of(kind: str) -> int:
    """Return the daily rate of a kind of item."""
    return _RATES.get(kind, 0)
