"""The one run every ratchet gate makes: apply its mode, run it, print the report."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING, Protocol, Self

from oo_ratchet.core.adapters.containment import Containment
from oo_ratchet.core.adapters.gatemode import Chosen, GateMode
from oo_ratchet.core.domain.errors import BoundaryError, StateError
from oo_ratchet.core.domain.mode import Mode, ModeError

from .gate_options import GateOptions

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink

    from .cli_run import Output

__all__ = ["Build", "Gate", "GateCommand", "GateOptions", "NoVerdictError", "Report"]

type Report = tuple[list[str], int]


class NoVerdictError(Exception):
    """A gate has no verdict to give: its source is missing or its state unreadable.

    The run exits 1. ``str()`` is the line the text report prints.
    """


class Gate(Protocol):
    """What one gate does with its options: report lines and an exit code."""

    def run(self) -> Report:
        """Execute the requested operation."""
        ...


type Build = Callable[[GateOptions, ProposalSink], Gate]
"""Make a gate from its options; ``goal propose`` also reports to the sink."""


class MissingSourceError(Exception):
    """The source a gate was given does not exist: an input error, exit 2."""


class GateCommand:
    """Run one gate verb and write its report.

    Locating the repository root can fail while a gate is built; that is a
    failing report, never a traceback. A gate whose project sets
    ``mode = "advise"`` exits 0 from ``check`` on a measured failure only.
    """

    _name: str
    _build: Build

    def __new__(cls, name: str, build: Build) -> Self:
        """Run gate ``name``; its ``[tool.oo-ratchet.<name>]`` table holds its mode.

        An empty ``name`` runs with no mode table: ``goal`` verbs always enforce.
        """
        self = super().__new__(cls)
        self._name = name
        self._build = build
        return self

    def main(self, options: GateOptions, output: Output, sink: ProposalSink) -> int:
        """Run the gate with ``options``, write its report and return its exit code."""
        try:
            chosen = self._mode(options)
        except (ModeError, BoundaryError, MissingSourceError) as exc:
            return output.refused(str(exc))
        try:
            lines, code = self._run(replace(options, advise=chosen.mode.advises), sink)
        except NoVerdictError as failure:
            return output.failed(failure)
        if chosen.held_back:
            lines = [*lines, GateMode.HELD_BACK]
        return output.report(lines, code, native=options.json)

    def _mode(self, options: GateOptions) -> Chosen:
        """Return the run's mode; first refuse a missing source or an outside path.

        Raises:
            MissingSourceError: the source does not exist.
        """
        if not self._name:
            return Chosen(Mode.ENFORCE, held_back=False)
        if not options.present:
            msg = f"Not found: {options.src}"
            raise MissingSourceError(msg)
        if options.judges:
            Containment.require(self._name, options.src, options.named_files)
        return GateMode.choose(
            options.src, self._name, options.base_ref, check=options.check
        )

    def _run(self, options: GateOptions, sink: ProposalSink) -> Report:
        """Build the gate and run it."""
        try:
            return self._build(options, sink).run()
        except StateError as exc:
            logging.getLogger(__name__).warning(
                "Gate state unreadable for %s (%s): %r",
                self._name or "goal",
                type(exc).__name__,
                str(exc),
            )
            raise NoVerdictError(f"FAIL: {exc}") from exc
