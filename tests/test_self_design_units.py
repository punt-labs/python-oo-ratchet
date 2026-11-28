"""The design scan of this package reports none of these findings."""

from __future__ import annotations

import pytest

from oo_ratchet.core.domain.findings import Rules
from tests.test_hollow_classes import own_findings

CLEARED = [
    (Rules.PRIMITIVE_PARAMS, "Declaration.finding"),
    (Rules.PRIMITIVE_PARAMS, "Module.finding"),
    (Rules.PRIMITIVE_PARAMS, "Metric.better_or_equal"),
    (Rules.PRIMITIVE_PARAMS, "Metric.strictly_better"),
    (Rules.PRIMITIVE_PARAMS, "Metric.classify"),
    (Rules.SPLIT_COHESION, "ModuleFacts"),
    (Rules.FEATURE_ENVY, "Operation.__new__"),
    (Rules.FEATURE_ENVY, "UpdatePlan.reconciling"),
    (Rules.FEATURE_ENVY, "ClassRules._stateless"),
    (Rules.FEATURE_ENVY, "ClumpOwners._parent"),
    (Rules.FEATURE_ENVY, "PlanApplier.apply"),
    (Rules.FEATURE_ENVY, "RingIntent._declared"),
    (Rules.ENVIED_DATA, "ModuleFacts"),
    (Rules.PRIMITIVE_PARAMS, "NameConvention.intent"),
]


@pytest.mark.parametrize(("rule", "symbol"), CLEARED)
def test_finding_is_not_reported(rule: str, symbol: str) -> None:
    assert (rule, symbol) not in own_findings()
