"""``goal show --next`` and ``--cause`` over design and design-advisory targets."""

from __future__ import annotations

import json
import re
import shlex
from typing import TYPE_CHECKING

from oo_ratchet.__main__ import main as dispatch
from tests.goal.test_goal_design import ADVISORY, LAYERS, DesignRunner, goal

if TYPE_CHECKING:
    import pytest

__all__ = ["goal"]

DESIGN = '[tool.oo-ratchet.goal.design]\nmode = "enforce"\nallow = 0\n'
SINGLE_CAUSE = "design:stateless-single-method:service"
BAG_CAUSE = "design-advisory:stateless-function-bag:cli"


def test_design_causes_use_rule_and_module_ids_enforced_first(
    goal: DesignRunner,
) -> None:
    goal.target(LAYERS + DESIGN + ADVISORY)
    code, out, _ = goal.show("--json")
    ids = [c["id"] for c in json.loads(out)["causes"]]
    assert code == 1
    assert ids == [SINGLE_CAUSE, BAG_CAUSE]


def test_text_lists_the_design_cause_with_its_id(goal: DesignRunner) -> None:
    goal.target(LAYERS + DESIGN + ADVISORY)
    _, out, _ = goal.show("--next", "2")
    assert f"(cause: {SINGLE_CAUSE})" in out
    assert out.index(SINGLE_CAUSE) < out.index(BAG_CAUSE)


def test_cause_of_the_advisory_target_exits_0_and_the_enforced_one_exits_1(
    goal: DesignRunner,
) -> None:
    goal.target(LAYERS + DESIGN + ADVISORY)
    assert goal.show("--cause", SINGLE_CAUSE)[0] == 1
    assert goal.show("--cause", BAG_CAUSE)[0] == 0


def test_cause_naming_an_undeclared_check_exits_2(
    goal: DesignRunner, capsys: pytest.CaptureFixture[str]
) -> None:
    goal.target(LAYERS + DESIGN)
    code, _, err = goal.show("--cause", BAG_CAUSE)
    assert code == 2
    assert "no design-advisory target is declared" in err


def test_misspelled_design_rule_is_a_usage_error_not_a_cleared_cause(
    goal: DesignRunner,
) -> None:
    goal.target(LAYERS + DESIGN + ADVISORY)
    code, out, err = goal.show("--cause", "design:stateles-single-method:service")
    assert (code, out) == (2, "")
    assert "unknown cause id" in err


def test_well_formed_design_cause_with_no_gaps_is_cleared(goal: DesignRunner) -> None:
    goal.target(LAYERS + DESIGN + ADVISORY)
    code, out, _ = goal.show("--cause", "design:size-cap:service")
    assert code == 0
    assert "cleared" in out


def test_advisory_advice_names_a_command_that_exists(goal: DesignRunner) -> None:
    goal.target(LAYERS + DESIGN + ADVISORY)
    _, out, _ = goal.show("--all")
    text = " ".join(out.split())
    assert "oo-ratchet design" in text
    assert "oo-ratchet design-advisory" not in text


def test_every_command_in_the_advice_names_the_source_and_runs(
    goal: DesignRunner,
) -> None:
    goal.target(LAYERS + DESIGN + ADVISORY)
    _, out, _ = goal.show("--all")
    commands = re.findall(r"`(oo-ratchet [^`]+)`", out)
    assert commands
    for command in commands:
        argv = shlex.split(command)[1:]
        assert "<src>" not in argv
        assert argv[1].endswith("src/app")
        assert dispatch(argv) in (0, 1)


def test_layers_cause_without_a_layers_target_is_unchanged(goal: DesignRunner) -> None:
    goal.target(DESIGN)
    code, _, err = goal.show("--cause", "layers:edge:x:y")
    assert code == 2
    assert "no layers target is declared" in err
