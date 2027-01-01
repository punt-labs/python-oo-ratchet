"""Run one ``oo-ratchet`` command: its global flags, its output and its usage event."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from itertools import takewhile
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Protocol, Self, runtime_checkable

import typer

from oo_ratchet import __version__
from oo_ratchet.commands import COMMANDS
from oo_ratchet.core.domain.errors import IncompleteScanError
from oo_ratchet.logging_config import LoggingSetupError, configure_diagnostic_log
from oo_ratchet.telemetry_settings import telemetry_config
from oo_ratchet.usage import Usage

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.gate_command import NoVerdictError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Settings:
    """The global output flags, given before the command path or after it."""

    json: bool = False
    verbose: bool = False
    quiet: bool = False

    @property
    def stderr_level(self) -> str:
        """Return the lowest log level echoed to stderr: INFO, WARNING or ERROR."""
        if self.verbose:
            return "INFO"
        return "ERROR" if self.quiet else "WARNING"

    def merged(self, values: Mapping[str, Any]) -> Self:
        """Add the flags a leaf command was given to these root flags.

        Raises:
            typer.BadParameter: ``--verbose`` and ``--quiet`` are both set.
        """
        given = {
            f.name: any((getattr(self, f.name), values.get(f.name)))
            for f in fields(self)
        }
        merged = replace(self, **given)
        if all((merged.verbose, merged.quiet)):
            msg = "--verbose and --quiet cannot be used together"
            raise typer.BadParameter(msg)
        return merged

    @classmethod
    def of(cls, ctx: typer.Context) -> Self:
        """Return the root flags stored on ``ctx``, or none when there are none."""
        root = ctx.find_root().obj
        return root if isinstance(root, cls) else cls()


@runtime_checkable
class _Reconfigurable(Protocol):
    """A text stream whose encoding errors can be changed, as stdout is."""

    def reconfigure(self, *, errors: str) -> None:
        """Change how the stream handles what it cannot encode."""


class Output:
    """Write one command's result: text lines, or one JSON value under ``--json``.

    Under ``--json`` stdout holds exactly one value: the command's own JSON
    view, an object holding its report lines and exit code, or an object
    holding ``error`` when it could not answer.
    """

    _command: str
    _json: bool

    def __new__(cls, command: str, *, as_json: bool) -> Self:
        """Write the result of ``command`` (for example ``oo check``)."""
        self = super().__new__(cls)
        self._command = command
        self._json = as_json
        return self

    @property
    def json(self) -> bool:
        """Return whether the result is one JSON value."""
        return self._json

    def report(self, lines: list[str], code: int, *, native: bool) -> int:
        """Write a command's report and return ``code``.

        ``native`` lines are already the command's JSON view and print as given.
        """
        if self._json and not native:
            body = {"command": self._command, "exit": code, "report": lines}
            lines = [json.dumps(body)]
        sys.stdout.writelines(line + "\n" for line in lines)
        return code

    def failed(self, failure: NoVerdictError) -> int:
        """Report a gate that had no verdict to give; return exit 1.

        The text report prints the failure's line; the ``{"error": ...}``
        object drops its ``FAIL:`` prefix.
        """
        if self._json:
            self.error(str(failure).removeprefix("FAIL: "))
        else:
            sys.stdout.write(f"{failure}\n")
        return 1

    def refused(self, message: str, code: int = 2) -> int:
        """Report input the command cannot run with on stderr; return ``code``."""
        sys.stderr.write(f"oo-ratchet {self._command}: error: {message}\n")
        if self._json:
            self.error(message)
        return code

    @staticmethod
    def error(message: str) -> None:
        """Write the one ``{"error": ...}`` object of a failed ``--json`` run."""
        sys.stdout.write(json.dumps({"error": message}) + "\n")


class Invocation:
    """Run one command with the diagnostic log open and its usage event recorded."""

    _started: ClassVar[int] = 0
    _noun: str
    _settings: Settings
    _output: Output

    def __new__(cls, noun: str, settings: Settings, output: Output) -> Self:
        """Run a command of ``noun`` with these flags, writing to ``output``."""
        self = super().__new__(cls)
        self._noun = noun
        self._settings = settings
        self._output = output
        return self

    @classmethod
    def started(cls) -> int:
        """Return how many commands this process has started running."""
        return cls._started

    @classmethod
    def answered(cls, args: Sequence[str], code: int) -> int:
        """Record the usage event of a command line Typer answered; return ``code``.

        Help (``-h``) and a usage error never reach a verb. The command they
        name, the first word that is not a flag, still records its event:
        ``pass`` for help, ``invalid`` for exit 2. A command line whose first
        word names no command records nothing. ``code`` is returned even when
        the diagnostic log cannot open.
        """
        words = takewhile(lambda arg: arg != "--", args)
        noun = next((word for word in words if not word.startswith("-")), "")
        if noun in COMMANDS:
            cls(noun, Settings(), Output(noun, as_json=False)).run(lambda _: code)
        return code

    def run(self, call: Callable[[ProposalSink], int]) -> int:
        """Run ``call`` and return its exit code; ``call`` gets the proposal sink.

        The command counts as started before the diagnostic log opens, so a
        refusal here is the command's own answer and is not reported again.
        """
        Invocation._started += 1
        # A file name that is not UTF-8 prints escaped, as it does on stderr.
        if isinstance(sys.stdout, _Reconfigurable):
            sys.stdout.reconfigure(errors="backslashreplace")
        try:
            configure_diagnostic_log(self._settings.stderr_level)
        except LoggingSetupError as exc:
            why = f"{exc}" if exc.__cause__ is None else f"{exc}: {exc.__cause__}"
            return self._output.refused(f"cannot open the diagnostic log: {why}")
        logger.info("Running %s (oo-ratchet %s)", self._noun, __version__)
        usage = Usage(COMMANDS)
        try:
            return self._recorded(call, usage)
        finally:
            usage.stop()

    def _recorded(self, call: Callable[[ProposalSink], int], usage: Usage) -> int:
        """Run ``call`` under its usage event; a crash is no verdict, exit 2.

        Starting capture is inside the guard: a working directory that is gone
        fails there, before any event exists. A crash in the call is recorded
        as ``error``. Either way the log file holds the traceback and stderr
        gets one error line naming the exception. A ``typer.Exit`` raised
        inside a gate is a crash too, never its exit code.
        """
        try:
            usage.start(telemetry_config(Path.cwd()))
            return usage.run(self._noun, lambda: self._guarded(call, usage))
        except Exception as exc:
            # Below the stderr echo level: the traceback stays in the log file.
            logger.info("%s gate traceback", self._noun, exc_info=True)
            text = str(exc)
            kind = type(exc).__name__
            named = f"{kind}: {text}" if text else kind
            return self._output.refused(f"failed unexpectedly: {named}")

    def _guarded(self, call: Callable[[ProposalSink], int], usage: Usage) -> int:
        try:
            return call(usage.proposal_sink())
        except IncompleteScanError as exc:
            # The gate did not see all of its input: never a pass, never a
            # plain FAIL that reads as a measured regression.
            return self._output.refused(f"incomplete scan: {exc}")
        except typer.BadParameter as exc:
            # A value the verb refused once it ran (a bad source selection,
            # a blank reason): an input error, exit 2, never a crash.
            return self._output.refused(exc.message)
