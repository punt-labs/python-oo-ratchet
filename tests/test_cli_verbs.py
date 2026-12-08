"""How a gate verb is wired to the option it sets."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.cli_verbs import GateVerb
from oo_ratchet.core.adapters.oogate import OoGate
from oo_ratchet.oo.cli import POLICY
from oo_ratchet.oo.tree import Scorer

if TYPE_CHECKING:
    from oo_ratchet.core.application.proposalports import ProposalSink
    from oo_ratchet.gate_options import GateOptions


def _gate(options: GateOptions, _sink: ProposalSink) -> OoGate:
    return OoGate(options, Scorer, POLICY)


def test_an_action_that_names_no_gate_option_is_refused_when_the_verb_is_built() -> (
    None
):
    """A misspelt action would set a key no gate reads and run the default view."""
    with pytest.raises(ValueError, match="'chek' is not a gate option"):
        GateVerb("oo", "chek", _gate)


@pytest.mark.parametrize("action", ["", "check", "rebaseline"])
def test_a_view_or_a_gate_option_builds(action: str) -> None:
    GateVerb("oo", action, _gate)
