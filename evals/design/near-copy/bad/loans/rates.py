"""Library-loan design evaluation fixture."""

from __future__ import annotations

from typing import ClassVar


class BookRates:
    _RATES: ClassVar[dict[str, int]] = {"novel": 2, "atlas": 3}

    def rate(self, kind: str) -> int:
        return self._RATES.get(kind, 0)


class DiscRates:
    _RATES: ClassVar[dict[str, int]] = {"film": 4, "album": 3}

    def rate(self, kind: str) -> int:
        return self._RATES.get(kind, 0)


class FileRates:
    _RATES: ClassVar[dict[str, int]] = {"ebook": 1, "audio": 2}

    def rate(self, kind: str) -> int:
        return self._RATES.get(kind, 0)


def rate_of(kind: str) -> int:
    """Return the daily rate of a kind of item."""
    return max(r.rate(kind) for r in (BookRates(), DiscRates(), FileRates()))
