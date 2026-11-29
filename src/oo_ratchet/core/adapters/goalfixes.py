"""The fix list and the single-cause status of ``goal show``, as prompt text."""

from __future__ import annotations

import json
import re
import shlex
import textwrap
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self

from oo_ratchet.core.adapters.goalfixjson import FixDocument
from oo_ratchet.core.adapters.goalview import GoalView
from oo_ratchet.core.application.goalplanner import DefaultPlanner
from oo_ratchet.core.domain.causes import Causes
from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.core.domain.remedies import Remedies

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.core.application.goalguard import Guarded
    from oo_ratchet.core.application.goalplanner import Step
    from oo_ratchet.core.domain.standings import Standings

DEFAULT_NEXT = 3
WIDTH = 76
GLUE = "\ue000"  # holds a command together while the prose around it wraps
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
    json: bool = False
    source: str = ""

    @staticmethod
    def arguments(roots: tuple[Path, ...], namespace: str | None) -> str:
        """Return shell-ready source arguments that select exactly ``roots``."""
        parts = [shlex.quote(str(root)) for root in roots]
        if namespace is not None:
            parts += ["--namespace", shlex.quote(namespace)]
        return " ".join(parts)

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
        atomic = re.sub(r"`[^`]*`", lambda m: m[0].replace(" ", GLUE), text)
        wrapped = textwrap.wrap(
            atomic,
            WIDTH,
            subsequent_indent="   ",
            break_on_hyphens=False,
            break_long_words=False,
        )
        lines = [line.replace(GLUE, " ") for line in wrapped]
        return [*lines, f"   (cause: {cause.id})"]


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

    _standings: Standings
    _trade_cap: int
    _request: FixRequest
    _guarded: Guarded | None

    def __new__(
        cls,
        standings: Standings,
        trade_cap: int,
        req: FixRequest,
        guarded: Guarded | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._standings = standings
        self._trade_cap = trade_cap
        self._request = req
        self._guarded = guarded
        return self

    def report(self) -> tuple[list[str], int]:
        """Return the report lines and the exit code.

        A goal loosened since the merge base adds a ``WARNING`` line to the
        text, or ``target_changed`` to the JSON, and never changes the code.
        """
        lines, code = self._answer()
        guarded = self._guarded
        if guarded is None or self._request.json:
            return lines, code
        return [*lines, *guarded.warnings()], code

    def _answer(self) -> tuple[list[str], int]:
        """Return the answer to the request, without the guard.

        A cleared cause exits 0 whatever the target's mode. Raises
        GoalConfigError or UnknownCauseError for a request that has no answer.
        """
        if self._request.cause is not None:
            return self._cause(self._request.cause)
        shown = self._request.shown()
        steps = self._planner().steps(self._standings)
        view = GoalView(self._standings)
        if self._request.json:
            document = self._base()
            every = self._planner().every_cause(self._standings)
            document.update(FixDocument(self._trade_cap).fields(steps, shown, every))
            return [json.dumps(document, sort_keys=True)], self._standings.exit_code
        lines = view.lines()
        if steps:
            lines += FixList(steps, shown, self._trade_cap).lines()
        return lines, self._standings.exit_code

    def _planner(self) -> DefaultPlanner:
        source = self._request.source
        return DefaultPlanner(Remedies(source=source) if source else Remedies())

    def _base(self) -> dict[str, Any]:
        """Return the report of the targets themselves, as a JSON-ready dictionary."""
        document: dict[str, Any] = json.loads(GoalView(self._standings).json_text())
        guarded = self._guarded
        changed = guarded is not None and bool(guarded.changes)
        document["target_changed"] = changed
        if guarded is not None and changed:
            document["target_base"] = guarded.base
            document["target_changes"] = [
                {"kind": c.kind, "detail": c.detail} for c in guarded.changes
            ]
        return document

    def _cause(self, cause_id: str) -> tuple[list[str], int]:
        self._request.check_alone()
        step = self._planner().step(self._standings, cause_id)
        code = 0 if step is None else self._code(step)
        if self._request.json:
            document = self._base()
            document.update(FixDocument(self._trade_cap).status(cause_id, step))
            return [json.dumps(document, sort_keys=True)], code
        gone = self._gone(cause_id) if step is None else None
        return CauseStatus(cause_id, step, gone).lines(), code

    def _code(self, step: Step) -> int:
        """Return the exit code of the target the cause belongs to."""
        check = step.cause.check
        return max(s.exit_code for s in self._standings.each if s.check == check)

    def _gone(self, cause_id: str) -> str | None:
        """Return the module the cause named when the tree no longer has it."""
        rings = {m: r for s in self._standings.each for m, r in s.rings.items()}
        module = Causes(rings).module_of(cause_id)
        known = frozenset().union(*(s.modules for s in self._standings.each))
        return module if module is not None and known and module not in known else None
