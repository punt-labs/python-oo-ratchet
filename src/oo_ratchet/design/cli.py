"""``oo-ratchet design <verb>``: OO design findings, advisory unless ``check``.

Invalid paths, refs or layer configuration exit 2.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Self

import typer

from oo_ratchet.cli_verbs import Call, Noun, Verb, option
from oo_ratchet.core.domain.findings import Rules

from .output import DesignOutput

__all__ = ["app"]

LAYERS = option(
    "layers",
    Annotated[
        Path | None,
        typer.Option(
            "--layers", metavar="FILE", help="a TOML layer table to use instead"
        ),
    ],
)
REQUIRED_BASE = option(
    "base_ref",
    Annotated[
        str,
        typer.Option(
            "--base-ref",
            metavar="REF",
            help="compare with the merge base of REF and HEAD",
        ),
    ],
    default=...,
)


class DesignVerb:
    """Run the design scan with or without a base, enforcing or not."""

    _enforce: bool

    def __new__(cls, *, enforce: bool) -> Self:
        """Make an added finding of a gate-capable rule exit 1 when ``enforce``."""
        self = super().__new__(cls)
        self._enforce = enforce
        return self

    def __call__(self, call: Call) -> int:
        """Scan the source and print the findings; return the exit code."""
        request = DesignOutput(
            call.options().src,
            call.values.get("layers"),
            call.values.get("base_ref"),
            enforce=self._enforce,
        )
        return request.run(call.output)


_GATE_CAPABLE = ", ".join(r for r in Rules.ordered() if r in Rules.GATE_CAPABLE)
"""The rules ``design check`` fails on, in report order, for its help."""

NOUN = Noun(
    "design",
    "Advisory OO design findings and optional layer checks.",
    (
        Verb(
            "list",
            "Print every finding; exit 0.",
            (LAYERS,),
            DesignVerb(enforce=False),
        ),
        Verb(
            "diff",
            "Print the findings the change adds and removes since the base, and "
            "the per-file metric deltas; exit 0.",
            (REQUIRED_BASE, LAYERS),
            DesignVerb(enforce=False),
        ),
        Verb(
            "check",
            "As diff, but exit 1 when the change adds a finding of a gate-capable "
            f"rule ({_GATE_CAPABLE}).",
            (REQUIRED_BASE, LAYERS),
            DesignVerb(enforce=True),
        ),
    ),
)

app = NOUN.app()
