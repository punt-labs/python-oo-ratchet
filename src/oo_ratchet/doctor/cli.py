"""``oo-ratchet doctor``: check the installation and say what is wrong."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from oo_ratchet.cli_verbs import Verb

from .probes import probe_results
from .results import Diagnosis

if TYPE_CHECKING:
    from oo_ratchet.cli_verbs import Call

_HELP = (
    "Check the installation: Python, git, the plugin's tools, this repository's "
    "configuration and the advisor key. Exit 1 when a required check fails."
)


def _doctor(call: Call) -> int:
    """Run every check, print the report and return 0, or 1 when one failed."""
    diagnosis = Diagnosis(probe_results(Path.cwd()))
    if call.output.json:
        sys.stdout.write(json.dumps(diagnosis.as_json()) + "\n")
    else:
        sys.stdout.write("\n".join(diagnosis.lines()) + "\n")
    return 0 if diagnosis.ok else 1


VERB = Verb("", _HELP, (), _doctor, sourced=False)
"""``oo-ratchet doctor``: it takes no source and no option but the output flags."""
