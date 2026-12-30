"""The design scan of this package reports none of these findings."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.adapters.tallyfiles import JsonTallyStore
from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.io_libraries import DOMAIN_IO
from oo_ratchet.core.domain.layer_table import LayerTable
from oo_ratchet.core.domain.tallies import Tally
from oo_ratchet.layers.scan import LayerScan
from oo_ratchet.layers.suggest_lists import RingLists
from oo_ratchet.source_set import SourceSelection
from tests.test_hollow_classes import own_findings

if TYPE_CHECKING:
    from pathlib import Path

CLEARED = [
    (Rules.ENVIED_DATA, "Finding.Site"),
    (Rules.PRIMITIVE_PARAMS, "Tally.rebased"),
    (Rules.SPLIT_COHESION, "JsonTallyStore"),
    (Rules.SPLIT_COHESION, "GatePolicy"),
    (Rules.SPLIT_COHESION, "LayerScan"),
    (Rules.SPLIT_COHESION, "RingLists"),
    (Rules.PRIMITIVE_PARAMS, "Declaration.finding"),
    (Rules.PRIMITIVE_PARAMS, "Module.finding"),
    (Rules.PRIMITIVE_PARAMS, "Metric.better_or_equal"),
    (Rules.PRIMITIVE_PARAMS, "Metric.strictly_better"),
    (Rules.PRIMITIVE_PARAMS, "Metric.classify"),
    (Rules.SPLIT_COHESION, "ModuleFacts"),
    (Rules.FEATURE_ENVY, "Operation.__new__"),
    (Rules.FEATURE_ENVY, "UpdatePlan.reconciling"),
    (Rules.FEATURE_ENVY, "_stateless"),
    (Rules.FEATURE_ENVY, "_parent"),
    (Rules.FEATURE_ENVY, "PlanApplier.apply"),
    (Rules.FEATURE_ENVY, "RingIntent._declared"),
    (Rules.ENVIED_DATA, "ModuleFacts"),
    (Rules.PRIMITIVE_PARAMS, "_NameConvention.intent"),
    (Rules.SPLIT_COHESION, "SourceTree"),
    (Rules.PRIMITIVE_PARAMS, "LayerTable.from_text"),
    (Rules.PRIMITIVE_PARAMS, "Verdict.refused"),
    (Rules.PRIMITIVE_PARAMS, "CouplingTargets.metric"),
    (Rules.PRIMITIVE_PARAMS, "_ExportChain.follow"),
]


@pytest.mark.parametrize(("rule", "symbol"), CLEARED)
def test_finding_is_not_reported(rule: str, symbol: str) -> None:
    assert (rule, symbol) not in own_findings()


LAYERS = '[tool.oo-ratchet.layers]\nentry = ["app.cli"]\ndomain = ["app.domain"]\n'


def test_held_edges_under_the_scan_own_config_equals_a_rescan(tmp_path: Path) -> None:
    pkg = tmp_path / "src" / "app"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "cli.py").write_text("X = 1\n")
    (pkg / "domain.py").write_text("from app import cli\n")
    config = LayerTable.from_text(LayerTable.Text(LAYERS, "t")).config()
    assert config is not None
    scan = LayerScan(SourceSelection(pkg), config)
    held = scan.held_edges(config, scan.modules, [])
    assert held == sorted(LayerScan(SourceSelection(pkg), config).edges)
    assert held


def test_tally_store_total_follows_the_last_save(tmp_path: Path) -> None:
    store = JsonTallyStore(tmp_path / "baseline.json")
    assert store.total() == 0
    store.save(Tally({"noqa": 2}, {"a.py": {"noqa": 2}}))
    assert store.total() == 2


def test_ring_header_names_the_package() -> None:
    assert any("pkg" in line for line in RingLists.header("pkg", DOMAIN_IO))
