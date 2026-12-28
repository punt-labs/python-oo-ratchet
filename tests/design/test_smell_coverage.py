"""The rule guide's coverage table names every design rule and every catalogue smell."""

from __future__ import annotations

from pathlib import Path

import pytest

from oo_ratchet.core.domain.smells import SMELLS

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "DESIGN.md"
CATALOGUE = (
    "Mysterious Name",
    "Duplicated Code",
    "Long Function",
    "Long Parameter List",
    "Global Data",
    "Mutable Data",
    "Divergent Change",
    "Shotgun Surgery",
    "Feature Envy",
    "Data Clumps",
    "Primitive Obsession",
    "Repeated Switches",
    "Loops",
    "Lazy Element",
    "Speculative Generality",
    "Temporary Field",
    "Message Chains",
    "Middle Man",
    "Insider Trading",
    "Large Class",
    "Alternative Classes with Different Interfaces",
    "Data Class",
    "Refused Bequest",
    "Comments",
)


def _rows() -> list[str]:
    text = GUIDE.read_text(encoding="utf-8")
    start = text.index("## Code Smell Coverage\n")
    end = text.index("\n## ", start + 1)
    return [line for line in text[start:end].splitlines() if line.startswith("| ")]


def _named(rule: str) -> list[str]:
    """Return the catalogue smells the tool prints for ``rule``."""
    printed = SMELLS[rule][0].replace(" or ", ", ").split(", ")
    return [smell for smell in printed if smell in CATALOGUE]


@pytest.mark.parametrize("rule", sorted(SMELLS))
def test_every_design_rule_is_in_the_coverage_table(rule: str) -> None:
    assert any(f"`{rule}`" in row for row in _rows())


@pytest.mark.parametrize("rule", sorted(rule for rule in SMELLS if _named(rule)))
def test_a_rule_is_listed_under_the_smell_the_tool_prints(rule: str) -> None:
    listed = {
        smell
        for smell in CATALOGUE
        for row in _rows()
        if row.startswith(f"| {smell} |") and f"`{rule}`" in row
    }
    assert listed == set(_named(rule))


@pytest.mark.parametrize("smell", CATALOGUE)
def test_every_catalogue_smell_has_a_row(smell: str) -> None:
    assert any(row.startswith(f"| {smell} |") for row in _rows())
