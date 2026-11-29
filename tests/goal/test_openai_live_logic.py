"""The live test's reply check, exercised against fake replies with no network."""

from __future__ import annotations

import re
import types
from pathlib import Path
from typing import Any

import httpx
import openai
import pytest

from oo_ratchet.core.adapters.openaitext import (
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT_SECONDS,
    MODEL_TIERS,
)
from oo_ratchet.core.domain.modelerror import ModelError
from tests.goal.test_openai_live import (
    _effort_verdicts,
    _extra_models,
    _live_client,
    _mismatches,
    _model_facts,
    _plain_problem,
    _probe_targets,
    _reply_problem,
)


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


def test_no_extra_models_when_the_variable_is_unset_or_blank() -> None:
    assert _extra_models(None) == []
    assert _extra_models("") == []
    assert _extra_models(" , ,") == []


def test_extra_models_are_split_trimmed_and_kept_in_order() -> None:
    assert _extra_models("gpt-6.2-sol, gpt-5.5-pro,gpt-6-luna") == [
        "gpt-6.2-sol",
        "gpt-5.5-pro",
        "gpt-6-luna",
    ]


@pytest.mark.parametrize("raw", ["GPT-6", "gpt 6", "gpt_6", "gpt-6;rm", "a/b", "é"])
def test_an_invalid_extra_model_id_is_refused(raw: str) -> None:
    with pytest.raises(ValueError, match="OO_RATCHET_LIVE_MODELS"):
        _extra_models(raw)


def test_more_than_eight_extra_models_are_refused() -> None:
    assert len(_extra_models(",".join(f"m{i}" for i in range(8)))) == 8
    with pytest.raises(ValueError, match="at most 8"):
        _extra_models(",".join(f"m{i}" for i in range(9)))


def test_probe_targets_follow_the_tier_table_then_the_extras(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "tests.goal.test_openai_live.MODEL_TIERS",
        {"low": "m-low", "medium": "m-mid", "high": "m-high"},
    )
    assert _probe_targets(["x-1", "m-mid"]) == [
        ("tier low", "m-low"),
        ("tier medium", "m-mid"),
        ("tier high", "m-high"),
        ("extra", "x-1"),
    ]


def test_a_trailing_comma_is_ignored() -> None:
    assert _extra_models("gpt-6,") == ["gpt-6"]


def _rejection() -> openai.BadRequestError:
    request = httpx.Request("POST", "https://api.example/v1/responses")
    response = httpx.Response(400, request=request)
    return openai.BadRequestError(
        "x", response=response, body={"type": "invalid_request_error"}
    )


class _Models:
    def __init__(self, missing: set[str]) -> None:
        self.missing = missing

    def retrieve(self, model: str) -> object:
        if model in self.missing:
            raise _rejection()
        return object()


class _Responses:
    """Rejects temperature unless allowed, and json_object when listed."""

    def __init__(
        self, allow_temperature: set[str], reject_json: set[str], reject_effort: str
    ) -> None:
        self.allow_temperature = allow_temperature
        self.reject_json = reject_json
        self.reject_effort = reject_effort

    def create(self, **kw: Any) -> object:
        model = kw["model"]
        if "temperature" in kw and model not in self.allow_temperature:
            raise _rejection()
        if "text" in kw and model in self.reject_json:
            raise _rejection()
        if kw.get("reasoning") == {"effort": self.reject_effort}:
            raise _rejection()
        return types.SimpleNamespace(output_text="x", status="completed")


class _Live:
    def __init__(
        self,
        missing: set[str] | None = None,
        allow_temperature: set[str] | None = None,
        reject_json: set[str] | None = None,
        reject_effort: str = "",
    ) -> None:
        self.models = _Models(missing or set())
        self.responses = _Responses(
            allow_temperature or set(), reject_json or set(), reject_effort
        )


def _problems(live: _Live, extra: list[str] | None = None) -> list[str]:
    targets = _probe_targets(extra or [])
    facts = _model_facts(live, targets)
    return _mismatches(facts, _effort_verdicts(live, MODEL_TIERS["high"]))


HIGH = MODEL_TIERS["high"]


def test_facts_matching_the_profiles_have_no_mismatch() -> None:
    assert _problems(_Live()) == []


def test_json_object_rejected_on_a_tier_whose_profile_accepts_it_is_named() -> None:
    (problem,) = _problems(_Live(reject_json={HIGH}))
    assert "tier high" in problem
    assert HIGH in problem
    assert "text.format=json_object" in problem
    assert "response_format=True" in problem


def test_temperature_accepted_where_the_profile_rejects_it_is_named() -> None:
    medium = MODEL_TIERS["medium"]
    (problem,) = _problems(_Live(allow_temperature={medium}))
    assert "tier medium" in problem
    assert medium in problem
    assert "temperature" in problem
    assert "temperature=False" in problem


def test_a_failed_model_lookup_is_named() -> None:
    low = MODEL_TIERS["low"]
    (problem,) = _problems(_Live(missing={low}))
    assert "tier low" in problem
    assert low in problem
    assert "model lookup" in problem


def test_extra_models_are_reported_but_not_asserted() -> None:
    live = _Live(missing={"x-1"}, allow_temperature={"x-1"}, reject_json={"x-1"})
    assert _problems(live, ["x-1"]) == []


def test_a_rejected_effort_is_named() -> None:
    (problem,) = _problems(_Live(reject_effort="medium"))
    assert problem.startswith("reasoning.effort=medium was rejected")


def test_probe_targets_drop_repeated_extras_keeping_first_occurrence() -> None:
    assert _probe_targets(["x-1", "x-2", "x-1", "x-2", "x-3"]) == [
        *_probe_targets([]),
        ("extra", "x-1"),
        ("extra", "x-2"),
        ("extra", "x-3"),
    ]


def test_probe_targets_drop_extras_equal_to_a_tier_id() -> None:
    assert _probe_targets([MODEL_TIERS["low"]]) == _probe_targets([])


def test_probe_targets_drop_both_kinds_of_duplicate() -> None:
    high = MODEL_TIERS["high"]
    assert _probe_targets(["x-1", high, "x-1", MODEL_TIERS["low"], "x-2"]) == [
        *_probe_targets([]),
        ("extra", "x-1"),
        ("extra", "x-2"),
    ]


class _Recording:
    def __init__(self, reply: object) -> None:
        self.sent: list[dict[str, Any]] = []
        self.reply = reply

        def create(**kw: Any) -> object:
            self.sent.append(kw)
            return self.reply

        self.responses = types.SimpleNamespace(create=create)


def test_the_plain_probe_has_no_json_mode_and_no_json_in_the_prompt() -> None:
    live = _Recording(types.SimpleNamespace(output_text="ok", status="completed"))
    assert _plain_problem(live, HIGH) is None
    (sent,) = live.sent
    assert "text" not in sent
    assert "json" not in sent["input"].lower()


def test_a_plain_probe_with_an_empty_reply_is_a_problem() -> None:
    live = _Recording(types.SimpleNamespace(output_text="", status="completed"))
    assert _plain_problem(live, HIGH) == "plain-text probe: reply text is empty"


def test_a_rejected_plain_probe_is_named() -> None:
    def refuse(**_: Any) -> object:
        raise _rejection()

    live = types.SimpleNamespace(responses=types.SimpleNamespace(create=refuse))
    problem = _plain_problem(live, HIGH)
    assert problem is not None
    assert problem.startswith("plain-text probe: rejected[")
