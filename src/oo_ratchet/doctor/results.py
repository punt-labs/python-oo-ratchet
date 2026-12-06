"""What ``oo-ratchet doctor`` reports: one result per check, and the diagnosis."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Self


class Status(Enum):
    """How one check came out. Only ``FAIL`` makes the whole diagnosis fail."""

    OK = "pass"
    WARN = "warn"
    FAIL = "fail"

    @property
    def mark(self) -> str:
        """Return the fixed-width word the text report prints for this status."""
        return {"pass": "ok", "warn": "warn", "fail": "FAIL"}[self.value]


@dataclass(frozen=True, slots=True)
class CheckResult:
    """One check: its name, how it came out, and what was found."""

    name: str
    status: Status
    detail: str = ""

    def line(self) -> str:
        """Return the report line: the mark, the name and the detail if any."""
        head = f"  {self.status.mark:<6}{self.name}"
        return f"{head}: {self.detail}" if self.detail else head

    def as_json(self) -> dict[str, str]:
        """Return the result as the JSON form lists it."""
        return {
            "name": self.name,
            "status": self.status.value,
            "detail": self.detail,
        }


class Diagnosis:
    """Every check of one run, in the order the checks were made."""

    _results: tuple[CheckResult, ...]

    def __new__(cls, results: Iterable[CheckResult]) -> Self:
        """Collect the results of one run, keeping their order."""
        self = super().__new__(cls)
        self._results = tuple(results)
        return self

    @property
    def ok(self) -> bool:
        """Return whether no check failed; warnings do not count."""
        return all(r.status is not Status.FAIL for r in self._results)

    def lines(self) -> list[str]:
        """Return one report line per check."""
        return [r.line() for r in self._results]

    def as_json(self) -> dict[str, object]:
        """Return the verdict and every check, for ``--json``."""
        return {"ok": self.ok, "checks": [r.as_json() for r in self._results]}
