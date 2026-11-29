"""The live test's reply check, exercised against fake replies with no network."""

from __future__ import annotations

import types
from typing import Any

import pytest

from tests.goal.test_openai_live import _reply_problem


def reply(text: Any, status: Any = "completed") -> Any:
    return types.SimpleNamespace(output_text=text, status=status)


def test_a_normal_reply_has_no_problem() -> None:
    assert _reply_problem(reply('{"ok": true}')) is None


def test_a_reply_without_a_status_attribute_is_accepted() -> None:
    assert _reply_problem(types.SimpleNamespace(output_text="x")) is None


@pytest.mark.parametrize("text", ["", None, 7])
def test_an_empty_or_non_text_reply_is_a_problem(text: Any) -> None:
    assert _reply_problem(reply(text)) == "reply text is empty"


def test_an_incomplete_reply_is_a_problem() -> None:
    assert _reply_problem(reply("partial", "incomplete")) == (
        "reply status is 'incomplete', not 'completed'"
    )
