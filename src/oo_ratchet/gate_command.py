"""The one command every ratchet gate runs: parse, run, apply its mode, print.

It also re-exports the command-line types a gate's ``cli`` module builds from.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from dataclasses import replace
from typing import Protocol, Self

from oo_ratchet.core.adapters.containment import Containment
from oo_ratchet.core.adapters.gatemode import Chosen, GateMode
from oo_ratchet.core.domain.errors import BoundaryError, StateError
from oo_ratchet.core.domain.mode import Mode, ModeError

from .gate_options import Flag, GateOptions, GateSpec, Kind, Needs

__all__ = [
    "Flag",
    "Gate",
    "GateCommand",
    "GateOptions",
    "GateSpec",
    "Kind",
    "Needs",
    "Report",
]

type Report = tuple[list[str], int]


class Gate(Protocol):
    """What one gate does with its parsed options: report lines and an exit code."""

    def run(self) -> Report:
        """Execute the requested operation."""
        ...


class GateCommand:
    """Parse one gate's command line, run the gate and print its report.

    Locating the repository root can fail while a gate is built; that is a
    failing report, never a traceback. A gate whose project sets
    ``mode = "advise"`` exits 0 from ``--check`` on a measured failure only.
    """

    _spec: GateSpec
    _build: Callable[[GateOptions], Gate]

    def __new__(cls, spec: GateSpec, build: Callable[[GateOptions], Gate]) -> Self:
        """Pair a gate's ``spec`` with ``build``, which makes the gate from options."""
        self = super().__new__(cls)
        self._spec = spec
        self._build = build
        return self

    def main(self, argv: list[str] | None = None) -> int:
        """Parse ``argv``, run the gate and return its exit code."""
        options = GateOptions.parse(self._spec, argv)
        try:
            chosen = self._mode(options)
        except (ModeError, BoundaryError) as exc:
            sys.stderr.write(f"{self._spec.prog}: error: {exc}\n")
            return 2
        lines, code = self._run(replace(options, advise=chosen.mode.advises))
        if chosen.held_back:
            lines = [*lines, GateMode.HELD_BACK]
        sys.stdout.writelines(line + "\n" for line in lines)
        return code

    def _mode(self, options: GateOptions) -> Chosen:
        """Return the run's mode; first refuse a path outside the repository."""
        if self._spec.name and options.judges:
            Containment.require(self._spec.name, options.src, options.named_files)
        if not self._spec.name:
            return Chosen(Mode.ENFORCE, held_back=False)
        return GateMode.choose(
            options.src, self._spec.name, options.base_ref, check=options.check
        )

    def _run(self, options: GateOptions) -> Report:
        try:
            return self._build(options).run()
        except StateError as exc:
            logging.getLogger(__name__).warning(
                "Gate state unreadable (%s): %r", type(exc).__name__, str(exc)
            )
            return [f"FAIL: {exc}"], 1
