"""``oo-ratchet <gate> <src> [flags]`` — dispatch to one of the ratchets."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar, Self

from oo_ratchet import __version__
from oo_ratchet.commands import COMMANDS as REGISTRY
from oo_ratchet.core.domain.errors import IncompleteScanError
from oo_ratchet.logging_config import DiagnosticLog, LoggingSetupError
from oo_ratchet.telemetry_settings import TelemetrySettings
from oo_ratchet.usage import Usage

logger = logging.getLogger(__name__)


class Dispatcher:
    """Route one command line to the gate its first argument names."""

    GATES: ClassVar[dict[str, Callable[..., int]]] = REGISTRY
    USAGE: ClassVar[str] = (
        "usage: oo-ratchet {oo,coupling,suppressions,design,layers,goal}"
        " <src> [flags]\n"
        "       oo-ratchet doctor [--json]\n"
        "       oo-ratchet version [--json]\n"
        "       oo-ratchet <gate> --help for that gate's flags"
    )
    VERSION_USAGE: ClassVar[str] = "usage: oo-ratchet version [--json]"

    _args: list[str]

    def __new__(cls, argv: list[str] | None) -> Self:
        """Take the command line ``argv``; ``None`` reads ``sys.argv[1:]``."""
        self = super().__new__(cls)
        self._args = sys.argv[1:] if argv is None else argv
        return self

    def run(self) -> int:
        """Run the named gate, or answer help and ``version`` itself.

        A bare ``oo-ratchet`` prints the help and succeeds, as ``--help`` does.
        """
        if self._args[:1] in ([], ["-h"], ["--help"]):
            sys.stdout.write(self.USAGE + "\n")
            return 0
        if self._args[0] == "version":
            return self._version()
        return self._dispatch()

    def _version(self) -> int:
        """Print ``oo-ratchet <version>``, or one JSON object under ``--json``."""
        rest = self._args[1:]
        if rest == []:
            sys.stdout.write(f"oo-ratchet {__version__}\n")
            return 0
        if rest == ["--json"]:
            payload = {"name": "oo-ratchet", "version": __version__}
            sys.stdout.write(json.dumps(payload) + "\n")
            return 0
        sys.stderr.write(f"{self.VERSION_USAGE}\n")
        return 2

    def _dispatch(self) -> int:
        name = self._args[0]
        gate = self.GATES.get(name)
        if gate is None:
            sys.stderr.write(f"oo-ratchet: unknown command {name!r}\n{self.USAGE}\n")
            return 2
        try:
            DiagnosticLog().configure()
        except LoggingSetupError as exc:
            sys.stderr.write(f"oo-ratchet: cannot open the diagnostic log: {exc}\n")
            return 2
        logger.info("Running %s gate (oo-ratchet %s)", name, __version__)
        usage = Usage(self.GATES)
        usage.start(TelemetrySettings(Path.cwd()).config())
        try:
            return usage.run(name, lambda: self._call(name, gate, usage))
        finally:
            usage.stop()

    def _call(self, name: str, gate: Callable[..., int], usage: Usage) -> int:
        """Run ``gate``; the goal gate also gets the telemetry sink for proposals."""
        extra = (usage.proposal_sink(),) if name == "goal" else ()
        try:
            return gate(self._args[1:], *extra)
        except IncompleteScanError as exc:
            # The gate did not see all of its input: never a pass, never a
            # plain FAIL that reads as a measured regression.
            sys.stderr.write(f"oo-ratchet {name}: error: incomplete scan: {exc}\n")
            return 2


def main(argv: list[str] | None = None) -> int:
    """Run the gate named by the first argument with the remaining arguments."""
    return Dispatcher(argv).run()


if __name__ == "__main__":
    sys.exit(main())
