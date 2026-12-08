"""``goal summary -h`` shows the starting commit, ``--since``, as optional."""

from __future__ import annotations

from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    import pytest


def test_goal_summary_help_shows_since_as_optional(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["goal", "summary", "-h"]) == 0
    usage = capsys.readouterr().out
    assert "--since" in usage
    assert "required" not in usage
