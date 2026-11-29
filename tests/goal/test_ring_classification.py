"""Goal mode's modules land in the ring the design names, under this repo's table."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest

from oo_ratchet.core.domain.layer_config import LayerConfig

ROOT = Path(__file__).resolve().parents[2]
CORE = "oo_ratchet.core"

RINGS: dict[str, tuple[str, ...]] = {
    "domain": (
        f"{CORE}.domain.goalspec",
        f"{CORE}.domain.gaps",
        f"{CORE}.domain.distance",
        f"{CORE}.domain.causes",
        f"{CORE}.domain.ranking",
        f"{CORE}.domain.remedies",
        f"{CORE}.domain.plans",
        f"{CORE}.domain.sourcetext",
        f"{CORE}.domain.modelerror",
        f"{CORE}.domain.judgments",
        f"{CORE}.domain.rounds",
    ),
    "application": (
        f"{CORE}.application.goalports",
        f"{CORE}.application.modelports",
        f"{CORE}.application.goalcheck",
        f"{CORE}.application.goalplanner",
        f"{CORE}.application.prompts",
        f"{CORE}.application.modelplanner",
        f"{CORE}.application.proposals",
        f"{CORE}.application.goalsummary",
        f"{CORE}.application.goalguard",
        f"{CORE}.application.summaryports",
    ),
    "adapters": (
        f"{CORE}.adapters.goalsettings",
        f"{CORE}.adapters.goalview",
        f"{CORE}.adapters.openaitext",
        f"{CORE}.adapters.openaidecisions",
        f"{CORE}.adapters.sourcefiles",
        f"{CORE}.adapters.scratchtree",
        f"{CORE}.adapters.goalevents",
        f"{CORE}.adapters.summaryview",
        f"{CORE}.adapters.headgoal",
        f"{CORE}.adapters.basegoal",
        f"{CORE}.adapters.goalpost",
        f"{CORE}.adapters.stablepaths",
        f"{CORE}.adapters.checkoutselection",
        "oo_ratchet.goal.gateinput",
        "oo_ratchet.goal.failures",
        "oo_ratchet.goal.treemeasure",
    ),
    "entry": ("oo_ratchet.goal.cli", "oo_ratchet.goal.summaryrun"),
}
CASES = [(ring, mod) for ring, mods in RINGS.items() for mod in mods]


def _pyproject() -> dict[str, Any]:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def config() -> LayerConfig:
    """Return the layer config built from this repository's own pyproject."""
    return LayerConfig(_pyproject()["tool"]["oo-ratchet"]["layers"])


@pytest.mark.parametrize(("ring", "module"), CASES)
def test_goal_module_lands_in_its_ring(
    config: LayerConfig, ring: str, module: str
) -> None:
    assert config.layer(module) == ring


def test_the_goal_package_marker_is_entry(config: LayerConfig) -> None:
    assert config.layer("oo_ratchet.goal") == "entry"


@pytest.mark.parametrize(
    ("module", "ring"),
    [
        (f"{CORE}.domain.report", "adapters"),
        (f"{CORE}.domain.apply", "application"),
    ],
)
def test_outer_ring_patterns_claim_misnamed_core_modules(
    config: LayerConfig, module: str, ring: str
) -> None:
    assert config.layer(module) == ring


def test_the_goal_table_in_pyproject_declares_the_layers_target() -> None:
    goal = _pyproject()["tool"]["oo-ratchet"]["goal"]
    assert goal["layers"] == {"mode": "enforce", "allow": 0}
