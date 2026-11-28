"""The design scan of this package reports none of these findings."""

from __future__ import annotations

import pytest

from oo_ratchet.core.domain.findings import Rules
from tests.test_hollow_classes import own_findings

CLEARED = [
    (Rules.ENVIED_DATA, "ModuleFacts"),
    (Rules.PRIMITIVE_PARAMS, "NameConvention.intent"),
]


@pytest.mark.parametrize(("rule", "symbol"), CLEARED)
def test_finding_is_not_reported(rule: str, symbol: str) -> None:
    assert (rule, symbol) not in own_findings()
