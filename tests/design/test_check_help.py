"""The help of ``design check`` names every rule that can fail it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main
from oo_ratchet.core.domain.findings import Rules

if TYPE_CHECKING:
    import pytest


def test_check_help_names_every_gate_capable_rule(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A rule that fails the check and is missing from its help misleads."""
    assert main(["design", "check", "-h"]) == 0
    shown = "".join(capsys.readouterr().out.replace("\u2502", "").split())
    missing = sorted(rule for rule in Rules.GATE_CAPABLE if rule not in shown)
    assert not missing, missing
