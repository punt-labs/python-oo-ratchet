"""``oo-ratchet oo <verb>``: the OO scores and their must-improve ratchet."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.cli_verbs import GateVerbs, Noun, Opt
from oo_ratchet.core.adapters.oogate import OoGate
from oo_ratchet.core.application.policy import GatePolicy

from .thresholds import OO_METRICS
from .tree import Scorer

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.gate_options import GateOptions

POLICY = GatePolicy(OO_METRICS.items)


def _gate(options: GateOptions, _sink: ProposalSink) -> OoGate:
    return OoGate(options, Scorer, POLICY)


_VERBS = GateVerbs("oo", _gate)


NOUN = Noun(
    "oo",
    "OO quality scores and their must-improve ratchet.",
    (
        _VERBS.verb(
            "show",
            "Print the OO scores against the targets; writes nothing. "
            "Exit 1 if a file misses a target.",
            (Opt.PER_FILE,),
        ),
        _VERBS.verb(
            "check",
            "Compare touched files with the base: exit 1 if a metric regressed "
            "or none improved.",
            (Opt.BASE_REF, Opt.REQUIRE_BASE, Opt.TRIPWIRE, Opt.ALLOW_NO_IMPROVEMENT),
        ),
        _VERBS.verb(
            "update",
            "Record the touched files' scores in the baseline after a passing check.",
            (Opt.BASE_REF, Opt.REQUIRE_BASE, Opt.ALLOW_CI_WRITE, Opt.SOURCE),
        ),
        _VERBS.verb(
            "reconcile",
            "Bring the baseline in line with the whole tree, never loosening a row.",
            (Opt.ALLOW_CI_WRITE, Opt.SOURCE),
        ),
        _VERBS.verb(
            "audit", "Exit 1 if a scored file is missing from the baseline.", ()
        ),
        _VERBS.verb(
            "rebaseline",
            "Reset the baseline, audited: the whole tree, or only each --file.",
            (Opt.REASON, Opt.FILES, Opt.ALLOW_CI_WRITE, Opt.SOURCE),
        ),
        _VERBS.verb(
            "relax",
            "Record a justified waiver for one file's scores, audited.",
            (Opt.FILE, Opt.JUSTIFY, Opt.ALLOW_CI_WRITE, Opt.SOURCE),
        ),
        _VERBS.verb("log", "Print the audit history.", ()),
    ),
)

app = NOUN.app()
