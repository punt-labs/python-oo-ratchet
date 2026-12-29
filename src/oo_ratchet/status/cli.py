"""``oo-ratchet status``: each gate's baseline and last audit entry, and the goal."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.cli_verbs import Verb
from oo_ratchet.core.adapters.enablement import Enablement, EnablementError
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.goal.failures import UNANSWERABLE, GoalInputError
from oo_ratchet.goal.measured import require_directories
from oo_ratchet.source_set import SourceSelection

from .report import Status

if TYPE_CHECKING:
    from oo_ratchet.cli_verbs import Call

_REFUSED: tuple[type[Exception], ...] = (
    StateError,
    GoalInputError,
    EnablementError,
    *UNANSWERABLE,
)
"""A bad source, a broken state file or goal: no status to read, exit 2."""

_HELP = (
    "Print each gate's baseline size and last audit entry, and how many goal "
    "checks are met, and whether oo-ratchet is enabled here. Reads only; exit 2 "
    "when a state file or the goal is broken."
)


def _read(call: Call) -> Status:
    """Return the status of the call's source, refusing a source as ``goal show`` does.

    Raises:
        GoalInputError: the source is missing or is not a package directory.
        StateError: a state file is unreadable or its layout is refused.
    """
    options = call.options()
    if not options.present:
        msg = f"Not found: {options.src}"
        raise GoalInputError(msg)
    selection = SourceSelection(options.src)
    require_directories(selection)
    return Status.of(selection)


def _status(call: Call) -> int:
    """Print the status and return 0, or 2 when the source or a state file is bad."""
    try:
        status = _read(call)
        enablement = Enablement.state_of(Path.cwd())
    except _REFUSED as exc:
        return call.output.refused(str(exc))
    if call.output.json:
        report = status.as_json() | {"enablement": enablement.as_json()}
        sys.stdout.write(json.dumps(report) + "\n")
    else:
        *gates, goal = status.lines()
        enabled = f"{'enabled':<13}{enablement.describe()}"
        sys.stdout.write("\n".join([*gates, enabled, goal]) + "\n")
    return 0


VERB = Verb("", _HELP, (), _status)
"""``oo-ratchet status``: it takes the source and the output flags."""
