"""The fix list and the single-cause status of ``goal show``, as prompt text."""

from __future__ import annotations

import json
import re
import shlex
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from oo_ratchet.core.application.goalplanner import DefaultPlanner
from oo_ratchet.core.domain.causes import Causes
from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.core.domain.remedies import Remedies
from oo_ratchet.core.domain.smallclasses import MOVES

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalplanner import Step
    from oo_ratchet.core.domain.causes import Cause
    from oo_ratchet.core.domain.distance import Standing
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
If number 1 is a finding of the design-advisory check above tier 0 and the \
code is right as it is, leave it: add a record to the reviewed list of \
[tool.oo-ratchet.goal.design-advisory] with its rule, path, symbol and your \
reason, then run this command again. \
The design list command prints when to leave each rule's findings.
If the change added gaps, say which in the commit message. When a check ends \
below its allowance, set its allow in pyproject.toml to the new count in the \
same commit; count every source the repository's gates scan. Never raise an \
allow. Do not open a pull request."""


GOAL = (
    "Goal: bring this Python package to the target declared in the\n"
    '[tool.oo-ratchet.goal] tables of pyproject.toml. A "gap" is one problem a\n'
    "check found. The target says how many gaps each check may have.\n"
    "\n"
    "Fixes are listed by priority, largest first, enforced checks before\n"
    "advisory ones. Priority is a problem's size times the weight of its tier.\n"
    "Size is how far over its limit it is, as a share of the limit (18 against\n"
    "a limit of 5 is 2.6). File measures, oversized code and entry functions\n"
    "are sized so. A class in the wrong place or too visible has the share of\n"
    "it that is not work, near 1 for a tiny class. Every other finding has\n"
    "size 1. The small classes of one package are one problem, and their sizes\n"
    "add up. The tiers are: tier 0 (weight 4), a forbidden import between\n"
    "layers or an oversized module, class or function; tier 1 (weight 2), a\n"
    "design problem in a class; tier 2 (weight 1), a measure of one file."
)


class _GoalView:
    """The goal text for the declared targets: how far off, or that it is met."""

    _standings: Standings

    def __new__(cls, standings: Standings) -> Self:
        """Bind the ``standings`` of every declared target."""
        self = super().__new__(cls)
        self._standings = standings
        return self

    def json_text(self) -> str:
        """Return the report as one JSON object with sorted keys."""
        every = self._standings
        totals = every.tier_totals()
        document: dict[str, Any] = {
            "version": 1,
            "met": every.met,
            "distance": {
                "total": every.excess,
                "tiers": {str(tier): n for tier, n in totals.items()},
            },
            "targets": [self._target(s) for s in every.each],
        }
        return json.dumps(document, sort_keys=True)

    @staticmethod
    def _target(s: Standing) -> dict[str, Any]:
        return {
            "check": s.check,
            "mode": s.target.mode.value,
            "allow": s.target.allow,
            "count": s.distance.count,
            "excess": s.excess,
            "met": s.met,
            "reviewed": len(s.target.reviewed),
        }

    def lines(self) -> list[str]:
        """Return the report lines."""
        if self._standings.met:
            met = [self._met(s) for s in self._standings.each]
            return [*met, *self._debt(), *self._left()]
        return [*self._unmet(), *self._left()]

    def _left(self) -> list[str]:
        """Return the line counting the findings recorded as reviewed, if any."""
        count = sum(len(s.target.reviewed) for s in self._standings.each)
        if not count:
            return []
        noun, verb = ("finding is", "is") if count == 1 else ("findings are", "are")
        return [
            (
                f"{count} design {noun} recorded as reviewed and {verb} not counted "
                "(reviewed, in [tool.oo-ratchet.goal.design-advisory])."
            )
        ]

    def _debt(self) -> list[str]:
        """Return what a met goal still owes: the gaps its allowances cover.

        A gap of the advisory design check is a judgement call, so the line
        for those says to review them. Every other allowed gap is to be fixed,
        and so is a Tier 0 gap that check counts (``domain-io``).
        """
        advisory = sum(
            gap.tier > 0
            for s in self._standings.each
            if s.check == "design-advisory"
            for gap in s.distance.gaps
        )
        owed = sum(s.distance.count for s in self._standings.each) - advisory
        return [*self._to_fix(owed), *self._to_review(advisory)]

    @staticmethod
    def _to_fix(owed: int) -> list[str]:
        if not owed:
            return []
        if owed == 1:
            return ["1 allowed gap remains. Fix it, then lower its check's allow to 0."]
        return [
            (
                f"{owed} allowed gaps remain. Fix them, then lower each check's "
                "allow to its new count."
            )
        ]

    @staticmethod
    def _to_review(count: int) -> list[str]:
        if not count:
            return []
        noun, each = (
            ("finding remains", "it") if count == 1 else ("findings remain", "each one")
        )
        return [
            (
                f"{count} allowed advisory design {noun}. Review {each}: fix it, or "
                "leave it when the code is right as it is. oo-ratchet design list "
                "says when to leave each rule's findings. Record a finding you "
                "leave under reviewed in [tool.oo-ratchet.goal.design-advisory], "
                "with the reason. Lower the allow of design-advisory when the "
                "count falls."
            )
        ]

    def _unmet(self) -> list[str]:
        every = self._standings
        tiers = ", ".join(f"tier {t}: {n}" for t, n in every.tier_totals().items())
        noun = "gap remains" if every.excess == 1 else "gaps remain"
        return [
            *GOAL.splitlines(),
            "",
            f"Where you are: the goal is NOT MET. {every.excess} {noun} ({tiers}).",
            *(self._stand(s) for s in every.each),
        ]

    @staticmethod
    def _met(s: Standing) -> str:
        met = f"The goal is met: the {s.check} check has "
        return met + f"{s.distance.count} gaps, {s.target.allow} allowed."

    @staticmethod
    def _stand(s: Standing) -> str:
        stance = "enforced" if s.target.mode.enforces else "advisory"
        allowed = f"{s.target.allow} allowed"
        return (
            f"The {s.check} check has {s.distance.count} ({allowed}); it is {stance}."
        )


class _FixDocument:
    """The JSON keys ``trade_cap``, ``next`` and ``causes`` for a ranked fix list."""

    _cap: int

    def __new__(cls, trade_cap: int) -> Self:
        """Bind ``trade_cap``, the most new lower-level gaps a fix may add.

        It is reported as the ``trade_cap`` key.
        """
        self = super().__new__(cls)
        self._cap = trade_cap
        return self

    def fields(
        self, steps: tuple[Step, ...], shown: int | None, every: tuple[Step, ...]
    ) -> dict[str, Any]:
        """Return the three keys: the cap, the first ``shown`` fixes, every cause.

        ``every`` holds the causes of tolerated gaps too, so a caller can tell
        which gaps a change added.
        """
        return {
            "trade_cap": self._cap,
            "next": [self.step(s) for s in steps[:shown]],
            "causes": [self.cause(s) for s in every],
        }

    @staticmethod
    def step(step: Step) -> dict[str, Any]:
        """Return one ranked fix as an object."""
        cause = step.cause
        return {
            "id": cause.id,
            "check": cause.check,
            "tier": cause.tier,
            "clears": cause.clears,
            "size": cause.shown_size,
            "priority": cause.shown_priority,
            "modules": cause.modules,
            "why": step.why,
            "advice": step.advice,
        }

    @staticmethod
    def cause(step: Step) -> dict[str, Any]:
        """Return one cause with each of its gaps."""
        cause = step.cause
        return {
            "id": cause.id,
            "check": cause.check,
            "tier": cause.tier,
            "size": cause.shown_size,
            "priority": cause.shown_priority,
            "gaps": [
                {"rule": g.rule, "module": g.module, "symbol": g.symbol}
                for g in cause.gaps
            ],
        }

    def status(self, cause_id: str, step: Step | None) -> dict[str, Any]:
        """Return the keys for ``--cause``: the cap and the cause's status."""
        if step is None:
            cleared = {"id": cause_id, "status": "cleared"}
            return {"trade_cap": self._cap, "cause": cleared}
        return {"trade_cap": self._cap, "cause": {**self.step(step), "status": "open"}}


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
        view = _GoalView(self._standings)
        if self._request.json:
            document = self._base()
            every = self._planner().every_cause(self._standings)
            document.update(_FixDocument(self._trade_cap).fields(steps, shown, every))
            return [json.dumps(document, sort_keys=True)], self._standings.exit_code
        lines = view.lines()
        if steps:
            lines += fix_lines(steps, shown, self._trade_cap)
        return lines, self._standings.exit_code

    def _planner(self) -> DefaultPlanner:
        return DefaultPlanner(Remedies(source=self._request.source))

    def _base(self) -> dict[str, Any]:
        """Return the report of the targets themselves, as a JSON-ready dictionary."""
        document: dict[str, Any] = json.loads(_GoalView(self._standings).json_text())
        return document

    def _cause(self, cause_id: str) -> tuple[list[str], int]:
        self._request.check_alone()
        step = self._planner().step(self._standings, cause_id)
        code = 0 if step is None else self._code(step)
        if self._request.json:
            document = self._base()
            document.update(_FixDocument(self._trade_cap).status(cause_id, step))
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
