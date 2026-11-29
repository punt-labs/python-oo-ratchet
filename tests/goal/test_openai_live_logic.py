"""The live test's reply check, exercised against fake replies with no network."""

from __future__ import annotations

import re
import types
from pathlib import Path
from typing import Any

import httpx
import pytest

from oo_ratchet.core.adapters.openaitext import (
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT_SECONDS,
)
from oo_ratchet.core.domain.modelerror import ModelError
from tests.goal.test_openai_live import _live_client, _reply_problem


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


KEY = "sk-fake-live-key"


def test_live_client_refuses_a_cleartext_remote_url_before_building(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: list[object] = []

    def counting(**kwargs: Any) -> None:
        built.append(kwargs)

    monkeypatch.setattr("openai.OpenAI", counting)
    env = {
        "OPENAI_API_KEY": KEY,
        "OO_RATCHET_LLM_BASE_URL": "http://attacker.example/v1",
    }
    with pytest.raises(ModelError) as caught:
        _live_client(env)
    assert caught.value.reason == "base_url_refused"
    assert "attacker" not in str(caught.value)
    assert built == []


def test_live_client_has_the_adapters_timeout_and_ignores_the_environment() -> None:
    client = _live_client({"OPENAI_API_KEY": KEY})
    assert client.timeout == DEFAULT_TIMEOUT_SECONDS
    assert client._client.timeout == httpx.Timeout(DEFAULT_TIMEOUT_SECONDS)
    assert vars(client._client)["_trust_env"] is False
    assert str(client.base_url) == DEFAULT_BASE_URL + "/"


DESIGN = Path(__file__).resolve().parents[2] / "docs/architecture/goal-mode-design.md"


def test_design_doc_states_the_default_base_url() -> None:
    text = DESIGN.read_text(encoding="utf-8")
    match = re.search(r"`OO_RATCHET_LLM_BASE_URL`, default `([^`]+)`", text)
    assert match is not None
    assert match.group(1) == DEFAULT_BASE_URL
