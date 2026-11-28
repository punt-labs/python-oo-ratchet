"""``oo-ratchet goal show SRC``: how far the layers check is from its target."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Self

from oo_ratchet.core.adapters.goalsettings import GoalSettings
from oo_ratchet.core.adapters.goalview import GoalView
from oo_ratchet.core.application.goalcheck import Gauge, GoalCheck
from oo_ratchet.core.domain.goalspec import GoalConfigError
from oo_ratchet.coupling.config import CouplingConfigError
from oo_ratchet.gate_options import GateCommand, GateOptions, GateSpec, Report
from oo_ratchet.layers.failures import FAILURES
from oo_ratchet.layers.scan import LayerScan
from oo_ratchet.source_set import SourceSelection

from .gateinput import CouplingGauge, LayersGauge, OoGauge

logger = logging.getLogger(__name__)

USAGE = "usage: oo-ratchet goal show [SRC ...] [--namespace NS]"
VERBS = ("show",)
UNANSWERABLE: tuple[type[Exception], ...] = (
    *FAILURES,
    GoalConfigError,
    CouplingConfigError,
)

SPEC = GateSpec(
    prog="oo-ratchet goal show",
    description="how far the package is from the goal declared in pyproject.toml",
    actions=(),
    modifiers=(),
)


class GoalInputError(Exception):
    """The question could not be answered: bad config, bad source, bad tree."""


class GoalRun:
    """Measure the layers target of one package and render where it stands."""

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

    def _report(self) -> Report:
        selection = SourceSelection(self._opts.src)
        pyproject = selection.layer_settings(parse=False).path
        spec = GoalSettings(pyproject).spec()
        root = pyproject.parent if pyproject is not None else Path.cwd()
        standings = tuple(
            GoalCheck(target, self._gauge(name, selection, root)).standing()
            for name, target in spec.declared()
        )
        return GoalView(standings).lines(), max(s.exit_code for s in standings)

    def _gauge(self, name: str, selection: SourceSelection, root: Path) -> Gauge:
        if name == "oo":
            return OoGauge(self._opts.src, root)
        if name == "coupling":
            return CouplingGauge(self._opts.src, root)
        return LayersGauge(LayerScan(selection), selection)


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
            return 0
        if self._args[:1] not in [[verb] for verb in VERBS]:
            sys.stderr.write(f"oo-ratchet goal: expected a verb\n{USAGE}\n")
            return 2
        return self._guarded()

    def _guarded(self) -> int:
        try:
            return GateCommand(SPEC, GoalRun).main(self._args[1:])
        except GoalInputError as exc:
            sys.stderr.write(f"oo-ratchet goal: {exc}\n")
            return 2
        except Exception as exc:
            # The traceback goes to the log file only (INFO is below the
            # stderr echo level, WARNING); the ERROR record carries the message.
            logger.info("goal show traceback", exc_info=True)
            logger.error("goal show failed unexpectedly: %s", exc)
            return 2


def main(argv: list[str] | None = None) -> int:
    """Run ``goal <verb> ...`` and return its exit code."""
    return _GoalCommand(argv).run()
