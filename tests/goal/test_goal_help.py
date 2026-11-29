"""``goal --help`` and ``goal summary --help`` exit 0 through SystemExit."""

from __future__ import annotations

import pytest

from oo_ratchet.gates import GATES

FLAGS = ("--namespace", "--json", "--next", "--all", "--cause", "--since")


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_goal_help_exits_0_through_system_exit_and_lists_every_flag(
    flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        GATES["goal"]([flag])
    out = capsys.readouterr().out
    assert raised.value.code == 0
    for name in (*FLAGS, "show", "summary", "guide"):
        assert name in out


def test_goal_summary_help_exits_0_and_names_since_and_json(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as raised:
        GATES["goal"](["summary", "--help"])
    out = capsys.readouterr().out
    assert raised.value.code == 0
    assert "--since" in out
    assert "--json" in out
