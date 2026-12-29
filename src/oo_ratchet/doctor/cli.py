"""``oo-ratchet doctor``: check the installation and say what is wrong."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.cli_verbs import Verb
from oo_ratchet.core.adapters.enablement import Enablement, EnablementError

from .probes import probe_results
from .results import CheckResult, Diagnosis, Status

if TYPE_CHECKING:
    from oo_ratchet.cli_verbs import Call

_HELP = (
    "Check the installation: Python, git, the plugin's tools, this repository's "
    "configuration, the advisor key and whether oo-ratchet and its plugin are on. "
    "Exit 1 when a required check fails."
)


def _doctor(call: Call) -> int:
    """Run every check, print the report and return 0, or 1 when one failed."""
    checks = probe_results(Path.cwd())
    enablement = None
    try:
        enablement = Enablement.state_of(Path.cwd())
    except EnablementError as exc:
        checks.append(CheckResult("enabled", Status.FAIL, str(exc)))
    diagnosis = Diagnosis(checks, enablement)
    if call.output.json:
        sys.stdout.write(json.dumps(diagnosis.as_json()) + "\n")
    else:
        sys.stdout.write("\n".join(diagnosis.lines()) + "\n")
    return 0 if diagnosis.ok else 1


VERB = Verb("", _HELP, (), _doctor, sourced=False)
"""``oo-ratchet doctor``: it takes no source and no option but the output flags."""
