"""The fix list and the single-cause status of ``goal show``, as prompt text."""

from __future__ import annotations

import json
import re
import shlex
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from oo_ratchet.core.adapters.goalfixjson import FixDocument
from oo_ratchet.core.adapters.goalview import GoalView
from oo_ratchet.core.application.goalplanner import DefaultPlanner
from oo_ratchet.core.domain.causes import Causes
from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.core.domain.remedies import Remedies
from oo_ratchet.core.domain.smallclasses import MOVES

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalplanner import Step
    from oo_ratchet.core.domain.causes import Cause
    from oo_ratchet.core.domain.gaps import Gap
    from oo_ratchet.core.domain.standings import Standings

DEFAULT_NEXT = 3
WIDTH = 76
GLUE = "\ue000"  # holds a command together while the prose around it wraps
RULES = """\
Work on number 1 only. When it is done, run the repository's checks and this \
command again.
Keep the change when all of these are true:
- Number 1 is cleared: this command with --cause and the cause id printed under \
it says so. A lower place in the list is not enough. When number 1 is the \
classes of a package, it lists fewer classes than before. Or the change is a trade: \
it removed a gap of a lower tier number and added gaps of a higher one.
- Of the tier counts above, the first one that changed went down.
- It added no more than the trade cap ({cap} here) of new gaps in the tiers \
after that one.
- No check that was within its allowance is now over it.
- The repository's checks pass.
Otherwise undo it and try another way. After three failed tries, or when the \
only fix raises the count of a lower tier number, stop and ask a person.
If the change added gaps, say which in the commit message. When a check ends \
below its allowance, set its allow in pyproject.toml to the new count in the \
same commit; count every source the repository's gates scan. Never raise an \
allow. Do not open a pull request."""


def _missing(module: str | None, known: frozenset[str]) -> bool:
    """Return whether a tree that lists modules no longer lists ``module``."""
    return module is not None and bool(known) and module not in known


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


@dataclass(frozen=True, slots=True)
class FixRequest:
    """What ``goal show`` was asked to list: ``--next``, ``--all``, ``--cause``."""

    next: int | None = None
    all: bool = False
    cause: str | None = None
    json: bool = False
    source: str = "<src>"

    @staticmethod
    def arguments(roots: tuple[Path, ...], namespace: str | None) -> str:
        """Return shell-ready source arguments that select exactly ``roots``.

        A root under the working directory is written relative to it.
        """
        here = Path.cwd()
        parts = [
            shlex.quote(str(r.relative_to(here) if r.is_relative_to(here) else r))
            for r in roots
        ]
        if namespace is not None:
            parts += ["--namespace", shlex.quote(namespace)]
        return " ".join(parts)

    def shown(self) -> int | None:
        """Return how many fixes to list, ``None`` for every one.

        Raises:
            GoalConfigError: ``--next`` and ``--all`` are combined, or the count
                is below 1.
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


def fix_lines(steps: tuple[Step, ...], shown: int | None, cap: int) -> list[str]:
    """Return the ranked fixes, owed or allowed, as the numbered list of the prompt.

    The lines are the fix list, what is left unshown, and the working rules.
    ``steps`` are the ranked steps and ``shown`` is how many to list (None for
    all). ``cap`` is the trade cap the working rules quote.
    """
    listed = steps[:shown]
    rest = len(steps) - len(listed)
    out = ["", "Fix these next, in this order:"]
    for number, step in enumerate(listed, 1):
        out += _item(number, step)
    if rest:
        more = _plural(rest, "more cause is", "more causes are")
        out.append(f"{more} not shown; run with --all to list them.")
    return [
        *out,
        "",
        *(line for rule in RULES.splitlines() for line in _rule(rule, cap)),
    ]


def _rule(rule: str, cap: int) -> list[str]:
    """Return one working rule wrapped, a list item indented under its dash."""
    indent = "  " if rule.startswith("- ") else ""
    return textwrap.wrap(rule.format(cap=cap), WIDTH, subsequent_indent=indent)


def _item(number: int, step: Step) -> list[str]:
    cause = step.cause
    clears = _plural(cause.clears, "gap", "gaps")
    if cause.modules > 1:
        clears += f" in {cause.modules} modules"
    size = f"Size {cause.shown_size:g}, priority {cause.shown_priority:g}."
    text = f"{number}. {step.why} {step.advice} Clears {clears}. {size}"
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


def _cause_status(cause_id: str, step: Step | None, gone: str | None) -> list[str]:
    """Return the status of one cause: cleared, or what remains and how to fix it.

    ``step`` is the cause's open step, ``None`` when it is cleared. ``gone``
    names the module a cleared cause pointed at that is no longer in the tree,
    if any.
    """
    if step is None:
        cleared = f"Cause {cause_id} is cleared: no gaps remain."
        if gone is None:
            return [cleared]
        return [cleared, f"The module {gone} is no longer in the tree."]
    cause = step.cause
    gaps = _plural(cause.clears, "gap", "gaps")
    modules = _plural(cause.modules, "module", "modules")
    return [
        f"Cause {cause_id}: {step.why}",
        step.advice,
        f"It has {gaps} in {modules} (tier {cause.tier}, size {cause.shown_size:g}):",
        *(f"  {_gap_line(cause, g)}".rstrip() for g in cause.gaps),
    ]


def _gap_line(cause: Cause, gap: Gap) -> str:
    """Return where one gap is; for a small class also what to do with it."""
    where = f"{gap.module} {gap.symbol}"
    if cause.package is None:
        return where
    return f"{where} ({gap.detail}): {MOVES[gap.rule]}"


class GoalAnswer:
    """The whole answer of ``goal show``: where it stands, the fixes or one cause."""

    _standings: Standings
    _trade_cap: int
    _request: FixRequest

    def __new__(cls, standings: Standings, trade_cap: int, req: FixRequest) -> Self:
        """Answer the request ``req`` over ``standings``.

        ``trade_cap`` is the cap the working rules quote.
        """
        self = super().__new__(cls)
        self._standings = standings
        self._trade_cap = trade_cap
        self._request = req
        return self

    def report(self) -> tuple[list[str], int]:
        """Return the report lines and the exit code.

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
            lines += fix_lines(steps, shown, self._trade_cap)
        return lines, self._standings.exit_code

    def _planner(self) -> DefaultPlanner:
        return DefaultPlanner(Remedies(source=self._request.source))

    def _base(self) -> dict[str, Any]:
        """Return the report of the targets themselves, as a JSON-ready dictionary."""
        document: dict[str, Any] = json.loads(GoalView(self._standings).json_text())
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
        return _cause_status(cause_id, step, gone), code

    def _code(self, step: Step) -> int:
        """Return the exit code of the target the cause belongs to."""
        check = step.cause.check
        return max(s.exit_code for s in self._standings.each if s.check == check)

    def _gone(self, cause_id: str) -> str | None:
        """Return the module the cause named when the tree no longer has it."""
        rings = {m: r for s in self._standings.each for m, r in s.rings.items()}
        module = Causes(rings).module_of(cause_id)
        known = frozenset[str]().union(*(s.modules for s in self._standings.each))
        return module if _missing(module, known) else None
