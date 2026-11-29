"""``oo-ratchet goal``: ``show`` the distance to the goal, ``summary``, ``guide``."""

from __future__ import annotations

import json
import logging
import sys
from importlib import resources
from itertools import takewhile
from typing import Self

from oo_ratchet.core.adapters.basegoal import BaseGoal
from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.adapters.goalfixes import FixRequest, GoalAnswer
from oo_ratchet.core.adapters.goalsettings import GoalSettings
from oo_ratchet.core.adapters.scratchtree import GitScratchTree
from oo_ratchet.core.application.goalcheck import GoalCheck
from oo_ratchet.core.application.goalguard import GoalGuard, Guarded
from oo_ratchet.core.domain.goalspec import GoalSpec
from oo_ratchet.core.domain.standings import Standings
from oo_ratchet.gate_command import (
    Flag,
    GateCommand,
    GateOptions,
    GateSpec,
    Kind,
    Report,
)
from oo_ratchet.source_set import SourceSelection

from .failures import UNANSWERABLE, GoalInputError
from .gateinput import GaugeSet
from .summaryrun import SUMMARY_SPEC, GoalSummaryRun

logger = logging.getLogger(__name__)

USAGE = (
    "usage: oo-ratchet goal show [SRC ...] [--namespace NS] [--json] "
    "[--next N | --all | --cause ID] [--base-ref REF]\n"
    "       oo-ratchet goal summary [SRC ...] [--namespace NS] --since SHA [--json]\n"
    "       oo-ratchet goal guide"
)
VERBS = ("show", "summary", "guide")
SPEC = GateSpec(
    prog="oo-ratchet goal show",
    description="how far the package is from the goal declared in pyproject.toml",
    actions=(),
    modifiers=(
        Flag("--json", Kind.SWITCH, "emit one JSON object"),
        Flag("--next", Kind.COUNT, "how many fixes to list (default 3)", "N"),
        Flag("--all", Kind.SWITCH, "list every cause"),
        Flag("--cause", Kind.OPTIONAL, "status and advice for one cause", "ID"),
        Flag("--base-ref", Kind.OPTIONAL, "warn if the goal loosened since REF", "REF"),
    ),
)


class GoalRun:
    """Measure every declared target of one package and render where it stands."""

    _opts: GateOptions

    def __new__(cls, options: GateOptions) -> Self:
        self = super().__new__(cls)
        self._opts = options
        return self

    def run(self) -> Report:
        """Return the report lines and the exit code, or raise GoalInputError."""
        if not self._opts.anchor.exists():
            msg = f"Not found: {self._opts.src}"
            raise GoalInputError(msg)
        try:
            return self._report()
        except UNANSWERABLE as exc:
            raise GoalInputError(str(exc)) from exc

    @staticmethod
    def _require_directories(selection: SourceSelection) -> None:
        """Refuse a source that is not a directory: a file would be scanned alone."""
        for root in selection.roots:
            if not root.is_dir():
                msg = f"Not a package directory: {root}"
                raise GoalInputError(msg)

    @staticmethod
    def _source_args(selection: SourceSelection) -> str:
        """Return the arguments that select what this run scanned."""
        return FixRequest.arguments(selection.roots, selection.namespace)

    def _report(self) -> Report:
        selection = SourceSelection(self._opts.src)
        self._require_directories(selection)
        pyproject = selection.layer_settings(parse=False).path
        spec = GoalSettings(pyproject).spec()
        checks = [GoalCheck(t, g) for t, g in GaugeSet(spec, selection).gauges()]
        standings = Standings(tuple(c.standing() for c in checks))
        o = self._opts
        request = FixRequest(
            o.next, o.all, o.cause, o.json, self._source_args(selection)
        )
        guarded = self._guarded(selection, spec)
        return GoalAnswer(standings, spec.trade_cap, request, guarded).report()

    def _guarded(self, selection: SourceSelection, spec: GoalSpec) -> Guarded | None:
        """Compare the goal with the merge base of ``--base-ref``; none without it."""
        ref = self._opts.base_ref
        if ref is None:
            return None
        root = GitRepo.stateless(selection.anchor).root
        if root is None or not selection.inside(root):
            msg = f"--base-ref needs {selection} inside a git repository"
            raise GoalInputError(msg)
        return GoalGuard(BaseGoal(GitScratchTree(root), selection, root)).check(
            ref, spec
        )


class _GoalCommand:
    """Route ``goal <verb> ...`` and turn every failure into an exit code.

    Exit 0 or 1 is an answer; exit 2 is no answer, so an agent that loops on
    exit 1 never mistakes a crash for "not met yet". Bad input prints the
    tool's one-line message on stderr and logs nothing. An unexpected
    exception logs its traceback at INFO (log file only) and one ERROR record
    (echoed to stderr). Telemetry records both exit-2 paths as ``invalid``,
    because ``Usage`` maps exit code 2 to that outcome, and ``Usage`` also
    logs a WARNING line, "Finished goal gate: invalid", on stderr.
    """

    _args: list[str]

    def __new__(cls, argv: list[str] | None) -> Self:
        self = super().__new__(cls)
        self._args = sys.argv[1:] if argv is None else argv
        return self

    def run(self) -> int:
        """Run the verb the first argument names."""
        if self._args[:1] in (["-h"], ["--help"]):
            sys.stdout.write(USAGE + "\n")
            raise SystemExit(0)
        if self._args[:1] not in [[verb] for verb in VERBS]:
            sys.stderr.write(f"oo-ratchet goal: expected a verb\n{USAGE}\n")
            self._refuse_json(self._args, "expected a verb: show, summary or guide")
            return 2
        return self._parsed()

    def _guide(self) -> int:
        """Print the prompt the slash command follows; it takes no arguments."""
        if self._args[1:]:
            sys.stderr.write(f"oo-ratchet goal guide: takes no arguments\n{USAGE}\n")
            return 2
        guide = resources.files("oo_ratchet.goal").joinpath("improve.md")
        sys.stdout.write(guide.read_text(encoding="utf-8"))
        return 0

    def _parsed(self) -> int:
        if self._args[0] == "guide":
            return self._guide()
        try:
            return self._guarded()
        except SystemExit as exc:
            # argparse exits 2 on a bad command line; --help exits 0 and is left alone.
            if exc.code not in (0, None):
                self._refuse_json(self._args, "invalid arguments; see stderr")
            raise

    def _command(self) -> GateCommand:
        if self._args[0] == "summary":
            return GateCommand(SUMMARY_SPEC, GoalSummaryRun)
        return GateCommand(SPEC, GoalRun)

    def _guarded(self) -> int:
        try:
            return self._command().main(self._args[1:])
        except GoalInputError as exc:
            sys.stderr.write(f"oo-ratchet goal: {exc}\n")
            self._refuse_json(self._args, str(exc))
            return 2
        except Exception as exc:
            # The traceback goes to the log file only (INFO is below the
            # stderr echo level, WARNING); the ERROR record carries the message.
            logger.info("goal show traceback", exc_info=True)
            logger.error("goal show failed unexpectedly: %s", exc)
            self._refuse_json(self._args, str(exc))
            return 2

    @staticmethod
    def _refuse_json(args: list[str], message: str) -> None:
        """Under --json, also say why there is no answer as one error object."""
        if _GoalCommand._json_requested(args):
            sys.stdout.write(json.dumps({"error": message}) + "\n")

    @staticmethod
    def _json_requested(args: list[str]) -> bool:
        """Return whether a token asks for JSON: ``--json`` or an argparse prefix.

        Matching tokens by hand never raises, unlike a second parser, which
        exits on ``--json=bad`` and would hide a valid ``--json`` beside it.
        ``--json=bad`` alone is not a request: it carries a value.
        """
        flags = takewhile(lambda arg: arg != "--", args)  # after "--" are paths
        return any(len(a) >= 3 and "--json".startswith(a) for a in flags)


def main(argv: list[str] | None = None) -> int:
    """Run ``goal <verb> ...`` and return its exit code."""
    return _GoalCommand(argv).run()
