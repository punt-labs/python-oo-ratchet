"""The fix list and the single-cause status of ``goal show``, as prompt text."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.goalview import GoalView
from oo_ratchet.core.application.goalplanner import DefaultPlanner
from oo_ratchet.core.domain.causes import Causes
from oo_ratchet.core.domain.goalspec import GoalConfigError

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalplanner import Step
    from oo_ratchet.core.domain.distance import Standing

DEFAULT_NEXT = 3
WIDTH = 76
RULES = (
    "Work on number 1. When it is done, run the repository's checks and run "
    "this command again. Work from the large structure down to the details. "
    "Keep the change only if cause number 1 is cleared (or it is a trade), the "
    "highest level whose count changed went down, the new gaps it added at "
    "lower levels, counted in every case, are no more than the trade cap "
    "({cap} here), and the repository's checks pass. If it traded, say so in "
    "the commit message. Do not open a pull request. If the same fix fails "
    "three times, stop and ask a person. Also stop and ask if the only fix "
    "makes a higher-priority count worse."
)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


@dataclass(frozen=True, slots=True)
class FixRequest:
    """What ``goal show`` was asked to list: ``--next``, ``--all``, ``--cause``."""

    next: int | None = None
    all: bool = False
    cause: str | None = None

    def shown(self) -> int | None:
        """Return how many fixes to list, ``None`` for every one.

        Raises GoalConfigError for a count below 1.
        """
        if self.all and self.next is not None:
            msg = "--next and --all cannot be combined"
            raise GoalConfigError(msg)
        if self.all:
            return None
        if self.next is None:
            return DEFAULT_NEXT
        if self.next < 1:
            msg = f"--next must be 1 or more, not {self.next}"
            raise GoalConfigError(msg)
        return self.next

    def check_alone(self) -> None:
        """Raise GoalConfigError when ``--cause`` is combined with a list flag."""
        if self.next is not None or self.all:
            msg = "--cause shows one cause; do not combine it with --next or --all"
            raise GoalConfigError(msg)


class FixList:
    """The ranked fixes of an unmet goal, as the numbered list of the prompt."""

    _steps: tuple[Step, ...]
    _shown: int | None
    _trade_cap: int

    def __new__(cls, steps: tuple[Step, ...], shown: int | None, cap: int) -> Self:
        self = super().__new__(cls)
        self._steps = steps
        self._shown = shown
        self._trade_cap = cap
        return self

    def lines(self) -> list[str]:
        """Return the fix list, what is left unshown, and the working rules."""
        shown = self._steps[: self._shown]
        rest = len(self._steps) - len(shown)
        out = ["", "Fix these next, in this order:"]
        for number, step in enumerate(shown, 1):
            out += self._item(number, step)
        if rest:
            more = _plural(rest, "more cause is", "more causes are")
            out.append(f"{more} not shown; run with --all to list them.")
        rules = textwrap.wrap(RULES.format(cap=self._trade_cap), WIDTH)
        return [*out, "", *rules]

    @staticmethod
    def _item(number: int, step: Step) -> list[str]:
        cause = step.cause
        clears = _plural(cause.clears, "gap", "gaps")
        if cause.modules > 1:
            clears += f" in {cause.modules} modules"
        text = f"{number}. {step.why} {step.advice} Clears {clears}."
        wrapped = textwrap.wrap(text, WIDTH, subsequent_indent="   ")
        return [*wrapped, f"   (cause: {cause.id})"]


class CauseStatus:
    """The status of one cause: cleared, or what remains and how to fix it."""

    _cause_id: str
    _step: Step | None
    _gone: str | None

    def __new__(cls, cause_id: str, step: Step | None, gone: str | None) -> Self:
        self = super().__new__(cls)
        self._cause_id = cause_id
        self._step = step
        self._gone = gone
        return self

    def lines(self) -> list[str]:
        """Return the report lines for the cause."""
        if self._step is None:
            cleared = f"Cause {self._cause_id} is cleared: no gaps remain."
            if self._gone is None:
                return [cleared]
            return [cleared, f"The module {self._gone} is no longer in the tree."]
        cause = self._step.cause
        gaps = _plural(cause.clears, "gap", "gaps")
        modules = _plural(cause.modules, "module", "modules")
        return [
            f"Cause {self._cause_id}: {self._step.why}",
            self._step.advice,
            f"It has {gaps} in {modules} (tier {cause.tier}):",
            *(f"  {g.module} {g.symbol}".rstrip() for g in cause.gaps),
        ]


class GoalAnswer:
    """The whole answer of ``goal show``: where it stands, the fixes or one cause."""

    _standing: Standing
    _trade_cap: int
    _request: FixRequest

    def __new__(cls, standing: Standing, trade_cap: int, request: FixRequest) -> Self:
        self = super().__new__(cls)
        self._standing = standing
        self._trade_cap = trade_cap
        self._request = request
        return self

    def report(self) -> tuple[list[str], int]:
        """Return the report lines and the exit code.

        A cleared cause exits 0 whatever the target's mode. Raises
        GoalConfigError or UnknownCauseError for a request that has no answer.
        """
        if self._request.cause is not None:
            return self._cause(self._request.cause)
        shown = self._request.shown()
        lines = GoalView(self._standing).lines()
        if not self._standing.met:
            steps = DefaultPlanner().steps(self._standing)
            lines += FixList(steps, shown, self._trade_cap).lines()
        return lines, self._standing.exit_code

    def _cause(self, cause_id: str) -> tuple[list[str], int]:
        self._request.check_alone()
        step = DefaultPlanner().step(self._standing, cause_id)
        code = 0 if step is None else self._standing.exit_code
        gone = self._gone(cause_id) if step is None else None
        return CauseStatus(cause_id, step, gone).lines(), code

    def _gone(self, cause_id: str) -> str | None:
        """Return the module the cause named when the tree no longer has it."""
        module = Causes(self._standing.rings).module_of(cause_id)
        known = self._standing.modules
        return module if module is not None and known and module not in known else None
