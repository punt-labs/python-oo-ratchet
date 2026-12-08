"""``goal -h`` lists the verbs; each verb's ``-h`` lists its flags; all exit 0."""

from __future__ import annotations

import pytest

from oo_ratchet.__main__ import main

VERBS = ("show", "summary", "propose", "guide")
FLAGS = {
    "show": ("--namespace", "--json", "--next", "--all", "--cause", "--base-ref"),
    "summary": ("--namespace", "--json", "--since"),
    "propose": ("--namespace", "--json", "--dry-run-prompt"),
    "guide": ("--json",),
}


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_goal_help_exits_0_and_lists_every_verb(
    flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["goal", flag]) == 0
    out = capsys.readouterr().out
    for verb in VERBS:
        assert verb in out


@pytest.mark.parametrize("verb", VERBS)
@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_each_goal_verb_help_exits_0_and_lists_its_flags(
    verb: str, flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["goal", verb, flag]) == 0
    out = capsys.readouterr().out
    assert f"oo-ratchet goal {verb}" in out
    for name in FLAGS[verb]:
        assert name in out, f"goal {verb} -h does not list {name}"
