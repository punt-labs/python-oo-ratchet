"""The ``goal`` usage text shows ``summary``'s starting commit as optional."""

from __future__ import annotations

import pytest

from oo_ratchet.goal.cli import main


def test_goal_help_shows_since_as_optional(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["--help"])
    assert stopped.value.code == 0
    usage = capsys.readouterr().out
    assert "summary [SRC ...] [--namespace NS] [--since SHA]" in usage
