"""Command-line entry point for the advisory design check."""

from __future__ import annotations

import argparse
from typing import Self

from oo_ratchet.gate_options import GateOptions

from .output import DesignOutput


class DesignCli:
    """Parse the design check's arguments and print its report."""

    _output: DesignOutput

    def __new__(cls, argv: list[str] | None) -> Self:
        """Parse ``argv`` (``sys.argv`` when None) into a design run."""
        self = super().__new__(cls)
        self._output = DesignOutput(GateOptions.namespace(cls._parser(), argv))
        return self

    def run(self) -> int:
        """Print the advisory report or an input error."""
        return self._output.run()

    @classmethod
    def _parser(cls) -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(
            prog="oo-ratchet design",
            description=cls._description(),
        )
        GateOptions.add_source(parser)
        parser.add_argument("--json", action="store_true", help="emit JSON")
        parser.add_argument("--layers", help="TOML layer configuration override")
        parser.add_argument(
            "--base-ref",
            metavar="REF",
            help="scan the merge base of REF and HEAD; report the findings "
            "the change adds and removes and the per-file metric deltas; "
            "advisory unless --enforce",
        )
        parser.add_argument(
            "--enforce",
            action="store_true",
            help="with --base-ref, exit 1 on an added finding of a "
            "gate-capable rule (layer-import, size-cap, thick-entry, "
            "unlayered-module, stateless-single-method)",
        )
        return parser

    @staticmethod
    def _description() -> str:
        return (
            "Advisory OO design and optional layer checks. Findings exit 0 "
            "unless --base-ref REF --enforce adds a gate-capable finding "
            "(exit 1); invalid paths, refs or layer configuration exit 2."
        )


def main(argv: list[str] | None = None) -> int:
    """Run the advisory design check."""
    return DesignCli(argv).run()
