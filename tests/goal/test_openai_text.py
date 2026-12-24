"""OpenAiText against a fake SDK client: request shape, errors, no network."""

from __future__ import annotations

import socket
import subprocess
import sys
import textwrap
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import httpx2
import openai
import pytest

from oo_ratchet.core.adapters.openaitext import (
    DEFAULT_BASE_URL,
    MODEL_TIERS,
    ModelProfile,
    OpenAiSettings,
    OpenAiText,
    _ModelChoice,
)
from oo_ratchet.core.domain.modelerror import ModelError

KEY = "sk-test-SECRET-0123456789"
PROMPT = "PROMPT-TEXT-with-source-code"
SRC = Path(__file__).resolve().parents[2] / "src" / "oo_ratchet" / "core"


@dataclass
class FakeReply:
    output_text: Any


class FakeResponses:
    def __init__(self, reply: Any = "planned", error: Exception | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.reply = reply
        self.error = error

    def create(self, **kwargs: Any) -> FakeReply:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return FakeReply(self.reply)


class FakeClient:
    def __init__(self, reply: Any = "planned", error: Exception | None = None) -> None:
        self.responses = FakeResponses(reply, error)


class Factory:
    """A client factory that records what it was asked to build."""

    def __init__(self, client: FakeClient) -> None:
        self.client = client
        self.built: list[tuple[str, str, float]] = []

    def __call__(self, key: str, base_url: str, timeout: float) -> FakeClient:
        self.built.append((key, base_url, timeout))
        return self.client


def make(
    client: FakeClient | None = None,
    env: dict[str, str] | None = None,
    **kwargs: Any,
) -> tuple[OpenAiText, FakeClient, Factory]:
    fake = client or FakeClient()
    factory = Factory(fake)
    environment = {"OPENAI_API_KEY": KEY} if env is None else env
    profiles = kwargs.pop("profiles", {})
    settings = OpenAiSettings(model=kwargs.pop("model", "gpt-x"), **kwargs)
    text = OpenAiText(
        settings, env=environment, client_factory=factory, profiles=profiles
    )
    return text, fake, factory


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    def refuse(*_: Any, **__: Any) -> NoReturn:
        raise AssertionError("a non-live test opened a socket")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    yield


def status_error(cls: type[openai.APIStatusError], code: int) -> openai.APIStatusError:
    request = httpx2.Request("POST", "https://api.example/v1/responses")
    body = {"type": "rate_limit_error", "message": f"{PROMPT} {KEY}"}
    response = httpx2.Response(code, request=request, json={"error": body})
    return cls(f"{PROMPT} {KEY}", response=response, body=body)


def test_openai_text_sends_store_false() -> None:
    text, client, _ = make(timeout_seconds=7.0)
    assert text.complete("hi") == "planned"
    (call,) = client.responses.calls
    assert call["store"] is False
    assert call["model"] == "gpt-x"
    assert call["input"] == "hi"
    assert call["timeout"] == 7.0


def test_request_holds_only_the_prompt_and_fixed_fields() -> None:
    text, client, _ = make()
    text.complete(PROMPT)
    (call,) = client.responses.calls
    assert set(call) == {"model", "input", "store", "timeout"}
    assert KEY not in repr(call)


def test_profile_parameters_sent_only_when_listed() -> None:
    table = {"both": ModelProfile(temperature=True, response_format=True)}
    text, client, _ = make(model="both", profiles=table, json_output=True)
    text.complete("a JSON object")
    assert client.responses.calls[0]["temperature"] == 0.0
    assert client.responses.calls[0]["text"] == {"format": {"type": "json_object"}}
    other, other_client, _ = make(model="unlisted", profiles=table, json_output=True)
    other.complete("x")
    assert set(other_client.responses.calls[0]) == {
        "model",
        "input",
        "store",
        "timeout",
    }


@pytest.mark.parametrize(
    ("error", "reason", "status"),
    [
        (
            openai.APITimeoutError(httpx2.Request("POST", "https://x")),
            "timeout",
            None,
        ),
        (
            openai.APIConnectionError(request=httpx2.Request("POST", "https://x")),
            "connection_error",
            None,
        ),
        (status_error(openai.RateLimitError, 429), "rate_limit_error", 429),
        (status_error(openai.InternalServerError, 500), "rate_limit_error", 500),
        (status_error(openai.AuthenticationError, 401), "rate_limit_error", 401),
        (openai.OpenAIError(f"{PROMPT} {KEY}"), "sdk_error", None),
    ],
)
def test_sdk_errors_become_model_error_without_leaks(
    error: Exception, reason: str, status: int | None
) -> None:
    text, _, _ = make(FakeClient(error=error))
    with pytest.raises(ModelError) as caught:
        text.complete(PROMPT)
    assert caught.value.reason == reason
    assert caught.value.status == status
    assert PROMPT not in str(caught.value)
    assert KEY not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_unusable_token_falls_back_to_api_error() -> None:
    error = status_error(openai.BadRequestError, 400)
    error.type = f"{KEY} not a token"
    text, _, _ = make(FakeClient(error=error))
    with pytest.raises(ModelError) as caught:
        text.complete(PROMPT)
    assert (caught.value.reason, caught.value.status) == ("api_error", 400)


@pytest.mark.parametrize("reply", ["", "  \n", None, 7])
def test_empty_or_non_text_reply_is_refused(reply: Any) -> None:
    text, _, _ = make(FakeClient(reply=reply))
    with pytest.raises(ModelError, match="empty_reply"):
        text.complete("x")


def test_reply_over_the_byte_cap_is_refused() -> None:
    text, _, _ = make(FakeClient(reply="é" * 6), max_reply_bytes=11)
    with pytest.raises(ModelError, match="reply_too_large") as caught:
        text.complete("x")
    assert "é" not in str(caught.value)


def test_reply_at_the_byte_cap_is_accepted() -> None:
    text, _, _ = make(FakeClient(reply="é" * 5), max_reply_bytes=10)
    assert text.complete("x") == "é" * 5


def test_model_choice_order_is_setting_then_environment_then_default() -> None:
    env = {"OO_RATCHET_MODEL": "low"}
    assert _ModelChoice("exact-id").resolve(env) == "exact-id"
    assert _ModelChoice("medium").resolve(env) == MODEL_TIERS["medium"]
    assert _ModelChoice(None).resolve(env) == MODEL_TIERS["low"]
    assert _ModelChoice(None).resolve({"OO_RATCHET_MODEL": "env-id"}) == "env-id"
    assert _ModelChoice("  ").resolve({}) == MODEL_TIERS["high"]
    assert _ModelChoice().resolve({"OO_RATCHET_MODEL": ""}) == MODEL_TIERS["high"]


def test_tier_table_names_the_three_tiers() -> None:
    assert set(MODEL_TIERS) == {"low", "medium", "high"}


def test_base_url_comes_only_from_the_llm_variable() -> None:
    other = {"OPENAI_BASE_URL": "https://elsewhere.example/v1"}
    _, _, factory = make(env={"OPENAI_API_KEY": KEY, **other})
    assert factory.built[0][1] == DEFAULT_BASE_URL
    mine = {"OO_RATCHET_LLM_BASE_URL": "http://127.0.0.1:9/v1"}
    _, _, factory = make(env={"OPENAI_API_KEY": KEY, **other, **mine})
    assert factory.built[0][1] == "http://127.0.0.1:9/v1"


def test_real_client_is_built_with_that_url_and_no_network() -> None:
    env = {"OPENAI_API_KEY": KEY, "OO_RATCHET_LLM_BASE_URL": "http://127.0.0.1:9/v1"}
    text = OpenAiText(OpenAiSettings("gpt-x", timeout_seconds=3.0), env=env)
    assert repr(text) == "OpenAiText(model='gpt-x')"


def test_key_is_read_once_from_the_named_variable() -> None:
    env = {"MY_KEY": KEY}
    text, client, factory = make(env=env, api_key_env="MY_KEY")
    env["MY_KEY"] = "changed"
    text.complete("x")
    assert factory.built == [(KEY, DEFAULT_BASE_URL, 60.0)]
    assert len(client.responses.calls) == 1


def test_key_never_appears_in_repr_or_str() -> None:
    text, _, _ = make()
    assert KEY not in repr(text)
    assert KEY not in str(text)
    assert KEY not in repr(vars(text))


@pytest.mark.parametrize("env", [{}, {"OPENAI_API_KEY": " "}])
def test_unset_key_variable_fails_closed(env: dict[str, str]) -> None:
    with pytest.raises(ModelError, match="api_key_unset") as caught:
        make(env=env)
    assert "OPENAI_API_KEY" not in str(caught.value)


def test_calls_log_sizes_and_never_text(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    text, _, _ = make(FakeClient(reply="REPLY-BODY"))
    text.complete(PROMPT)
    logged = caplog.text
    assert "bytes" in logged
    assert PROMPT not in logged
    assert "REPLY-BODY" not in logged
    assert KEY not in logged


def test_error_log_carries_no_prompt_or_key(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    text, _, _ = make(FakeClient(error=status_error(openai.RateLimitError, 429)))
    with pytest.raises(ModelError):
        text.complete(PROMPT)
    assert PROMPT not in caplog.text
    assert KEY not in caplog.text


BLOCKER = textwrap.dedent(
    """
    import importlib, pathlib, sys

    class Block:
        def find_spec(self, name, path=None, target=None):
            if name == "openai" or name.startswith("openai."):
                raise ImportError("openai is blocked")
            return None

    sys.meta_path.insert(0, Block())
    core = pathlib.Path(sys.argv[1])
    for ring in ("domain", "application"):
        for path in sorted((core / ring).glob("*.py")):
            stem = "" if path.stem == "__init__" else "." + path.stem
            importlib.import_module(f"oo_ratchet.core.{ring}{stem}")
    try:
        importlib.import_module("oo_ratchet.core.adapters.openaitext")
    except ImportError:
        print("rings-ok adapter-blocked")
    else:
        print("blocker did not block")
    """
)


def test_domain_and_application_rings_import_without_openai() -> None:
    done = subprocess.run(
        [sys.executable, "-c", BLOCKER, str(SRC)],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "rings-ok adapter-blocked"


TIER_IDS = {"low": "gpt-6.1-terra", "medium": "gpt-6.2-sol", "high": "gpt-6.2-astra"}


def tier_call(model: str, prompt: str, **settings: Any) -> dict[str, Any]:
    client = FakeClient()
    OpenAiText(
        OpenAiSettings(model, **settings),
        env={"OPENAI_API_KEY": KEY},
        client_factory=Factory(client),
    ).complete(prompt)
    (call,) = client.responses.calls
    return call


@pytest.mark.parametrize("model", list(TIER_IDS.values()))
def test_default_settings_never_send_json_mode_or_temperature(model: str) -> None:
    call = tier_call(model, "hi")
    assert "text" not in call
    assert "temperature" not in call


@pytest.mark.parametrize("model", list(TIER_IDS.values()))
def test_json_output_asks_for_json_and_never_temperature(model: str) -> None:
    call = tier_call(model, "Reply with a JSON object", json_output=True)
    assert call["text"] == {"format": {"type": "json_object"}}
    assert "temperature" not in call


def test_json_output_without_json_in_the_prompt_is_refused_before_a_request() -> None:
    client = FakeClient()
    text = OpenAiText(
        OpenAiSettings(TIER_IDS["high"], json_output=True),
        env={"OPENAI_API_KEY": KEY},
        client_factory=Factory(client),
    )
    with pytest.raises(ModelError) as caught:
        text.complete(PROMPT)
    assert caught.value.reason == "json_mode_needs_json_prompt"
    assert PROMPT not in str(caught.value)
    assert caught.value.__context__ is None
    assert client.responses.calls == []


def test_the_json_word_check_ignores_case() -> None:
    call = tier_call(TIER_IDS["low"], "answer in Json please", json_output=True)
    assert "text" in call


def test_json_output_on_an_unknown_model_sends_no_json_mode() -> None:
    call = tier_call("some-other-model", "hi", json_output=True)
    assert "text" not in call
    assert "temperature" not in call


def test_unknown_model_sends_neither() -> None:
    call = tier_call("some-other-model", "hi")
    assert "text" not in call
    assert "temperature" not in call


def test_tiers_resolve_to_the_decided_models() -> None:
    assert dict(MODEL_TIERS) == TIER_IDS
    for tier, model in TIER_IDS.items():
        assert _ModelChoice(tier).resolve({}) == model


def test_the_default_model_is_the_high_tier() -> None:
    assert _ModelChoice().resolve({}) == "gpt-6.2-astra"
    client = FakeClient()
    OpenAiText(env={"OPENAI_API_KEY": KEY}, client_factory=Factory(client)).complete(
        "x"
    )
    assert client.responses.calls[0]["model"] == "gpt-6.2-astra"
    for tier, model in TIER_IDS.items():
        client = FakeClient()
        OpenAiText(
            OpenAiSettings(model=tier),
            env={"OPENAI_API_KEY": KEY},
            client_factory=Factory(client),
        ).complete("x")
        assert client.responses.calls[0]["model"] == model
