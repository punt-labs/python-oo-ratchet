"""Which ``goal propose`` flow a command line asks for: one cause, or the whole goal."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .nextflow import NextFlow
from .proposeflow import ProposeFlow

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.source_set import SourceSelection


@dataclass(frozen=True, slots=True)
class Ask:
    """How the command line asked: a dry run, JSON output, and where events go."""

    dry_run: bool
    as_json: bool
    sink: ProposalSink | None


def flow_for(
    selection: SourceSelection, cause: str | None, ask: Ask
) -> ProposeFlow | NextFlow:
    """Return the flow for the named ``cause``, or for the whole goal without one."""
    if cause is None:
        return NextFlow(
            selection, dry_run=ask.dry_run, as_json=ask.as_json, sink=ask.sink
        )
    return ProposeFlow(
        selection, cause, dry_run=ask.dry_run, as_json=ask.as_json, sink=ask.sink
    )
