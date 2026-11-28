"""Library-loan design evaluation fixture."""

from __future__ import annotations

from typing import Protocol


class RateSource(Protocol):
    def rate(self) -> int: ...
