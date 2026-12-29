"""What ``oo-ratchet doctor`` reports: one result per check, and the diagnosis."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from oo_ratchet.core.domain.enablestate import EnableState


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
    _enablement: EnableState | None

    def __new__(
        cls, results: Iterable[CheckResult], enablement: EnableState | None = None
    ) -> Self:
        """Collect the results of one run, keeping their order."""
        self = super().__new__(cls)
        self._results = tuple(results)
        self._enablement = enablement
        return self

    @property
    def ok(self) -> bool:
        """Return whether no check failed; warnings do not count."""
        return all(r.status is not Status.FAIL for r in self._results)

    def lines(self) -> list[str]:
        """Return one report line per check, then whether oo-ratchet is on."""
        state = self._enablement
        if state is None:
            return [r.line() for r in self._results]
        on = CheckResult("enabled", Status.OK, state.describe())
        return [r.line() for r in (*self._results, on)]

    def as_json(self) -> dict[str, object]:
        """Return the verdict, every check and the enablement, for ``--json``."""
        report: dict[str, object] = {
            "ok": self.ok,
            "checks": [r.as_json() for r in self._results],
        }
        if self._enablement is not None:
            report["enablement"] = self._enablement.as_json()
        return report
