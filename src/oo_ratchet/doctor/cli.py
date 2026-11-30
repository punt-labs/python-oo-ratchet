"""``oo-ratchet doctor``: check the installation and say what is wrong."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Self

from .probes import Probes
from .results import Diagnosis


class _DoctorCommand:
    """Parse ``doctor``'s arguments, run the checks and print the report."""

    _args: list[str]

    def __new__(cls, argv: list[str] | None) -> Self:
        self = super().__new__(cls)
        self._args = sys.argv[1:] if argv is None else argv
        return self

    def run(self) -> int:
        """Return 0 when no check failed, 1 when one did; argparse exits 2."""
        options = self._parser().parse_args(self._args)
        diagnosis = Diagnosis(Probes(Path.cwd()).results())
        if options.json:
            sys.stdout.write(json.dumps(diagnosis.as_json()) + "\n")
        else:
            sys.stdout.write("\n".join(diagnosis.lines()) + "\n")
        return 0 if diagnosis.ok else 1

    @staticmethod
    def _parser() -> argparse.ArgumentParser:
        parser = argparse.ArgumentParser(
            prog="oo-ratchet doctor",
            description="check the installation: Python, git, the plugin's tools, "
            "this repository's configuration and the advisor key",
        )
        parser.add_argument("--json", action="store_true", help="emit one JSON object")
        return parser


def main(argv: list[str] | None = None) -> int:
    """Run ``doctor`` and return its exit code."""
    return _DoctorCommand(argv).run()
