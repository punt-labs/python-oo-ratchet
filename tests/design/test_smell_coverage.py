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


@pytest.mark.parametrize("rule", sorted(SMELLS))
def test_every_design_rule_is_in_the_coverage_table(rule: str) -> None:
    assert any(f"`{rule}`" in row for row in _rows())


@pytest.mark.parametrize("smell", CATALOGUE)
def test_every_catalogue_smell_has_a_row(smell: str) -> None:
    assert any(row.startswith(f"| {smell} |") for row in _rows())
