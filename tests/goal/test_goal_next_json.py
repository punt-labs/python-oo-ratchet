"""``goal show --json`` with the fix list: trade_cap, next, causes and --cause."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from tests.goal.test_goal_next import (
    CLI_EDGE,
    ENFORCE,
    SERVICE_EDGE,
    UP_EDGE,
    broken,
    show,
)
from tests.layers_repo import PYPROJECT, LayersRepo

if TYPE_CHECKING:
    import pytest

__all__ = ["broken"]


def body_of(out: str) -> dict[str, Any]:
    """Return the one JSON object ``out`` holds."""
    body: dict[str, Any] = json.loads(out)
    return body


def test_next_honors_the_count_and_causes_lists_all(
    broken: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = show(broken, capsys, "--json", "--next", "2")
    body = body_of(out)
    assert code == 1
    assert [n["id"] for n in body["next"]] == [CLI_EDGE, SERVICE_EDGE]
    assert [c["id"] for c in body["causes"]] == [CLI_EDGE, SERVICE_EDGE, UP_EDGE]
    assert body["trade_cap"] == 5
    assert list(body["next"][0]) == sorted(body["next"][0])


def test_all_lists_every_cause_in_next(
    broken: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    _, out, _ = show(broken, capsys, "--json", "--all")
    assert len(body_of(out)["next"]) == 3


def test_met_goal_has_empty_lists(
    broken: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    broken.edit("kernel", "")
    broken.edit("service", "")
    _, out, _ = show(broken, capsys, "--json")
    body = body_of(out)
    assert (body["next"], body["causes"]) == ([], [])


def test_trade_cap_is_the_configured_one(
    broken: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    cap = "\n[tool.oo-ratchet.goal]\ntrade-cap = 2\n"
    broken.write("pyproject.toml", PYPROJECT + cap + ENFORCE)
    _, out, _ = show(broken, capsys, "--json")
    assert body_of(out)["trade_cap"] == 2


def test_cause_status_open_and_cleared(
    broken: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = show(broken, capsys, "--json", "--cause", UP_EDGE)
    cause = body_of(out)["cause"]
    assert (code, cause["status"], cause["id"]) == (1, "open", UP_EDGE)
    assert cause["clears"] == 1
    assert "why" in cause
    assert "gaps" not in cause
    assert "reason" not in cause
    code, out, _ = show(broken, capsys, "--json", "--cause", "layers:io:app.zzz")
    assert code == 0
    assert body_of(out)["cause"] == {"id": "layers:io:app.zzz", "status": "cleared"}


def test_unknown_cause_is_one_error_object(
    broken: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = show(broken, capsys, "--json", "--cause", "bogus")
    assert code == 2
    assert list(body_of(out)) == ["error"]


def test_causes_keeps_the_gaps_a_target_tolerates(
    broken: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    """A caller verifying the trade cap needs every gap identity, tolerated or not."""
    tolerant = '\n[tool.oo-ratchet.goal.layers]\nmode = "enforce"\nallow = 3\n'
    broken.write("pyproject.toml", PYPROJECT + tolerant)
    code, out, _ = show(broken, capsys, "--json")
    body = body_of(out)
    assert (code, body["met"]) == (0, True)
    assert [n["id"] for n in body["next"]] == [CLI_EDGE, SERVICE_EDGE, UP_EDGE]
    assert [c["id"] for c in body["causes"]] == [CLI_EDGE, SERVICE_EDGE, UP_EDGE]
