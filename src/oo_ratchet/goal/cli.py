"""``oo-ratchet goal <verb>``: how far the package is from its goal, and what next."""

from __future__ import annotations

import json
import logging
import sys
from importlib import resources
from typing import TYPE_CHECKING, Annotated, Self

import typer

from oo_ratchet.cli_verbs import Call, GateVerb, Noun, Verb, option
from oo_ratchet.core.adapters.goalfixes import FixRequest, GoalAnswer
from oo_ratchet.core.adapters.goalpost import GoalPost, GuardedReport
from oo_ratchet.core.domain.errors import IncompleteScanError
from oo_ratchet.gate_command import Build, Report
from oo_ratchet.source_set import SourceSelection

from .failures import UNANSWERABLE, GoalInputError
from .measured import require_directories, standings_of
from .proposerun import GoalProposeRun
from .summaryrun import GoalSummaryRun

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.gate_options import GateOptions

__all__ = ["GoalRun", "GoalVerb", "app"]

logger = logging.getLogger(__name__)


class GoalRun:
    """Measure every declared target of one package and render where it stands."""

    _opts: GateOptions

    def __new__(cls, options: GateOptions, _sink: ProposalSink | None = None) -> Self:
        """Bind the options of one ``goal show`` run."""
        self = super().__new__(cls)
        self._opts = options
        return self

    def run(self) -> Report:
        """Return the report lines and the exit code, or raise GoalInputError."""
        if not self._opts.present:
            msg = f"Not found: {self._opts.src}"
            raise GoalInputError(msg)
        try:
            return self._report()
        except UNANSWERABLE as exc:
            raise GoalInputError(str(exc)) from exc

    @staticmethod
    def _source_args(selection: SourceSelection) -> str:
        """Return the arguments that select what this run scanned."""
        return FixRequest.arguments(selection.roots, selection.namespace)

    def _report(self) -> Report:
        selection = SourceSelection(self._opts.src)
        require_directories(selection)
        post = GoalPost(selection)
        spec = post.spec()
        standings = standings_of(spec, selection)
        o = self._opts
        request = FixRequest(
            o.next, o.all, o.cause, o.json, self._source_args(selection)
        )
        guarded = post.check(self._opts.base_ref, spec)
        answer = GoalAnswer(standings, spec.trade_cap, request).report()
        return GuardedReport(guarded, as_json=o.json).apply(answer)


class GoalVerb:
    """Run one goal verb; every failure is exit 2, with no answer.

    Exit 0 or 1 is an answer; exit 2 is no answer, so an agent that loops on
    exit 1 never mistakes a crash for "not met yet". Bad input prints the
    tool's one-line message on stderr. An unexpected exception logs its
    traceback at INFO (log file only) and prints one error line on stderr.
    Under ``--json`` both also print one ``{"error": ...}`` object.
    """

    _verb: GateVerb

    def __new__(cls, build: Build) -> Self:
        """Run the goal gate ``build`` makes; its JSON is its own view."""
        self = super().__new__(cls)
        self._verb = GateVerb("", "", build, native=True)
        return self

    def __call__(self, call: Call) -> int:
        """Return the verb's exit code: 0 met, 1 not met, 2 no answer."""
        try:
            verb = self._verb
            return verb(call)
        except GoalInputError as exc:
            return call.output.refused(str(exc))
        except (typer.TyperException, IncompleteScanError):
            # Usage errors and an incomplete scan get the shared handling
            # every gate's verb gets.
            raise
        except Exception as exc:
            # The traceback goes to the log file only (INFO is below the
            # stderr echo level, WARNING); stderr gets the one error line.
            logger.info("goal failed unexpectedly: %s", exc, exc_info=True)
            return self._crashed(call, exc)

    @staticmethod
    def _crashed(call: Call, exc: Exception) -> int:
        """Report an unexpected exception as no answer; return exit 2."""
        return call.output.refused(f"failed unexpectedly: {exc}")


def guide(call: Call) -> int:
    """Print the prompt the improve slash command follows."""
    text = resources.files("oo_ratchet.goal").joinpath("improve.md")
    body = text.read_text(encoding="utf-8")
    sys.stdout.write(json.dumps({"guide": body}) + "\n" if call.output.json else body)
    return 0


NEXT = option(
    "next",
    Annotated[
        int | None,
        typer.Option("--next", metavar="N", help="how many fixes to list (default 3)"),
    ],
)
ALL = option(
    "all",
    Annotated[bool, typer.Option("--all", help="list every cause")],
    default=False,
)
CAUSE = option(
    "cause",
    Annotated[
        str | None,
        typer.Option("--cause", metavar="ID", help="only this cause"),
    ],
)
GOAL_BASE = option(
    "base_ref",
    Annotated[
        str | None,
        typer.Option(
            "--base-ref", metavar="REF", help="warn if the goal loosened since REF"
        ),
    ],
)
SINCE = option(
    "since",
    Annotated[
        str | None,
        typer.Option(
            "--since",
            metavar="SHA",
            help="the commit the session started at "
            "(default: where the branch left main)",
        ),
    ],
)
DRY_RUN_PROMPT = option(
    "dry_run_prompt",
    Annotated[
        bool,
        typer.Option(
            "--dry-run-prompt",
            help="print the request that would be sent, and send nothing",
        ),
    ],
    default=False,
)

NOUN = Noun(
    "goal",
    "How far the package is from the goal declared in pyproject.toml.",
    (
        Verb(
            "show",
            "Print each check's gaps against its allowance and the next fixes; "
            "exit 1 when an enforced check is not met.",
            (NEXT, ALL, CAUSE, GOAL_BASE),
            GoalVerb(lambda o, _s: GoalRun(o)),
        ),
        Verb(
            "summary",
            "Print how the code moved since a commit, measured from git history.",
            (SINCE,),
            GoalVerb(lambda o, _s: GoalSummaryRun(o)),
        ),
        Verb(
            "propose",
            "Ask a model for a step-by-step plan to fix the next cause.",
            (CAUSE, DRY_RUN_PROMPT),
            GoalVerb(GoalProposeRun),
        ),
        Verb(
            "guide",
            "Print the instructions the improve command follows.",
            (),
            guide,
            sourced=False,
        ),
    ),
)

app = NOUN.app()
