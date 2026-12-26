"""``design list`` names the code smell of each rule and when to leave it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main
from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.smells import SMELLS

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

BAG = (
    "class Bag:\n    def a(self) -> int:\n        return 1\n\n"
    "    def b(self) -> int:\n        return 2\n"
)


def test_list_prints_the_smell_and_when_to_leave_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "bag.py").write_text(BAG)
    code = main(["design", "list", str(package)])
    out = capsys.readouterr().out
    assert code == 0
    heading = out.index("stateless-function-bag (1):")
    smell = out.index("  smell: Lazy Element.", heading)
    leave = out.index("  leave it when: ", smell)
    assert leave < out.index("bag.py:1  Bag", heading)
    assert (out.count("  smell: "), out.count("  leave it when: ")) == (1, 1)


def test_every_rule_has_a_smell_and_a_reason_to_leave_it() -> None:
    assert set(SMELLS) == {str(rule) for rule in Rules}
    for name, leave in SMELLS.values():
        assert name
        assert leave.endswith(".")


def test_a_gate_capable_rule_says_the_gate_refuses_a_new_finding() -> None:
    """Leaving a finding is for one already there: ``design check`` fails a new one."""
    refuses = "design check fails a change that adds one."
    for rule in Rules:
        assert (refuses in Rules(rule).guidance) == (rule in Rules.GATE_CAPABLE), rule


def test_a_tier_0_rule_is_never_a_judgement_call() -> None:
    for rule in Rules.TIER0:
        assert SMELLS[rule][1].startswith("never: "), rule
