"""OpenAiText keeps the prompt and the key inside one request to the named host."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from typing import Any

import anyio
import httpx2
import openai
import pytest

from oo_ratchet.core.adapters.openaitext import OpenAiSettings, OpenAiText
from oo_ratchet.core.domain.modelerror import ModelError
from tests.goal.test_openai_text import (
    KEY,
    PROMPT,
    FakeClient,
    FakeReply,
    make,
    status_error,
)

BODY = {
    "id": "resp_1",
    "object": "response",
    "created_at": 0,
    "status": "completed",
    "model": "gpt-x",
    "output": [
        {
            "type": "message",
            "id": "msg_1",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": "ok", "annotations": []}],
        }
    ],
    "parallel_tool_calls": True,
    "tool_choice": "auto",
    "tools": [],
}


class Wire:
    """Records every request and every proxy transport the HTTP layer builds."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.transport_args: list[dict[str, Any]] = []

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return httpx2.Response(200, json=BODY)

    def transport(self, **kwargs: Any) -> httpx2.MockTransport:
        self.transport_args.append(kwargs)
        return httpx2.MockTransport(self.handler)


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch) -> Wire:
    stub = Wire()
    monkeypatch.setattr("httpx2._client.HTTPTransport", stub.transport)
    return stub


@pytest.fixture
def sdk_loggers() -> Iterator[None]:
    """Reset the SDK loggers so the test sees what the adapter sets."""
    names = ("openai", "httpx2", "httpcore2")
    saved = [logging.getLogger(n).level for n in names]
    for name in names:
        logging.getLogger(name).setLevel(logging.NOTSET)
    yield
    for name, level in zip(names, saved, strict=True):
        logging.getLogger(name).setLevel(level)


def real(env: dict[str, str]) -> OpenAiText:
    return OpenAiText(OpenAiSettings("gpt-x"), env={"OPENAI_API_KEY": KEY, **env})


@pytest.mark.usefixtures("sdk_loggers")
def test_sdk_loggers_never_record_the_prompt_or_key(
    wire: Wire, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    logging.getLogger().setLevel(logging.DEBUG)
    assert real({}).complete(PROMPT) == "ok"
    assert wire.requests
    assert PROMPT not in caplog.text
    assert KEY not in caplog.text


def test_environment_cannot_steer_headers_proxy_or_host(
    wire: Wire,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    steer = {
        "OPENAI_CUSTOM_HEADERS": "X-Leak: 1",
        "OPENAI_ORG_ID": "org-x",
        "OPENAI_PROJECT_ID": "proj-x",
        "HTTPS_PROXY": "http://proxy.example:3128",
        "HTTP_PROXY": "http://proxy.example:3128",
        "ALL_PROXY": "http://proxy.example:3128",
        "SSL_CERT_FILE": str(tmp_path / "missing.pem"),
        "OPENAI_BASE_URL": "https://elsewhere.example/v1",
    }
    for name, value in steer.items():
        monkeypatch.setenv(name, value)
    text = real({"OO_RATCHET_LLM_BASE_URL": "http://127.0.0.1:9/v1"})
    assert text.complete("hi") == "ok"
    (request,) = wire.requests
    assert request.url.host == "127.0.0.1"
    sent = {name.lower() for name in request.headers}
    assert not sent & {"x-leak", "openai-organization", "openai-project"}
    assert all("proxy" not in args for args in wire.transport_args)


@pytest.mark.usefixtures("wire")
def test_environment_is_restored_after_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_ORG_ID", "org-x")
    real({})
    assert os.environ["OPENAI_ORG_ID"] == "org-x"


@pytest.mark.parametrize(
    "url",
    [
        "https://api.openai.com/v1",
        "https://proxy.example:8443/v1",
        "http://127.0.0.1:9/v1",
        "http://127.9.9.9/v1",
        "http://localhost:8080/v1",
        "http://[::1]:8080/v1",
    ],
)
def test_base_url_accepted(url: str) -> None:
    _, _, factory = make(env={"OPENAI_API_KEY": KEY, "OO_RATCHET_LLM_BASE_URL": url})
    assert factory.built[0][1] == url


@pytest.mark.parametrize(
    "url",
    [
        "http://attacker.example/v1",
        "http://10.0.0.5/v1",
        "http://localhost.attacker.example/v1",
        "https://user:pw-SECRET@api.example/v1",
        "http://user:pw-SECRET@127.0.0.1/v1",
        "https:///v1",
        "ftp://127.0.0.1/v1",
        "api.example/v1",
        "https://api.example:notaport/v1",
    ],
)
def test_base_url_refused_without_echoing_it(url: str) -> None:
    with pytest.raises(ModelError) as caught:
        make(env={"OPENAI_API_KEY": KEY, "OO_RATCHET_LLM_BASE_URL": url})
    assert caught.value.reason == "base_url_refused"
    assert "SECRET" not in str(caught.value)
    assert "attacker" not in str(caught.value)


class RaisingReply:
    @property
    def output_text(self) -> str:
        raise RuntimeError(f"boom {KEY}")


class BadResponses:
    def __init__(self, error: type[Exception]) -> None:
        self.error = error

    def create(self, **_: Any) -> Any:
        error = self.error

        class Bad:
            @property
            def output_text(self) -> str:
                raise error(f"boom {KEY}")

        return Bad()


class BadClient:
    def __init__(self, error: type[Exception]) -> None:
        self.responses = BadResponses(error)


@pytest.mark.parametrize("error", [RuntimeError, ValueError, AttributeError])
def test_failing_output_text_is_a_bad_reply(error: type[Exception]) -> None:
    text = OpenAiText(
        OpenAiSettings("gpt-x"),
        env={"OPENAI_API_KEY": KEY},
        client_factory=lambda _key, _url, _timeout: BadClient(error),
    )
    with pytest.raises(ModelError) as caught:
        text.complete(PROMPT)
    assert caught.value.reason == "bad_reply"
    assert KEY not in str(caught.value)
    assert KEY not in repr(caught.value.args)
    assert caught.value.__context__ is None


def test_unexpected_error_from_create_is_mapped() -> None:
    text, _, _ = make(FakeClient(error=RuntimeError(f"boom {KEY}")))
    with pytest.raises(ModelError) as caught:
        text.complete(PROMPT)
    assert caught.value.reason == "sdk_error"
    assert KEY not in str(caught.value)
    assert caught.value.__context__ is None


@pytest.mark.parametrize(
    "cls",
    [
        openai.RateLimitError,
        openai.InternalServerError,
        openai.AuthenticationError,
        openai.BadRequestError,
    ],
)
def test_failure_keeps_no_sdk_exception_in_its_chain(
    cls: type[openai.APIStatusError],
) -> None:
    text, _, _ = make(FakeClient(error=status_error(cls, 429)))
    with pytest.raises(ModelError) as caught:
        text.complete(PROMPT)
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_reply_object_is_untouched_when_fine() -> None:
    text, _, _ = make(FakeClient(reply="fine"))
    assert text.complete("x") == "fine"
    assert FakeReply("a").output_text == "a"


def test_reply_with_a_lone_surrogate_is_a_bad_reply() -> None:
    text, _, _ = make(FakeClient(reply="\ud800abc"))
    with pytest.raises(ModelError) as caught:
        text.complete("x")
    assert caught.value.reason == "bad_reply"
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None
    assert "abc" not in str(caught.value)


def test_prompt_with_a_lone_surrogate_is_refused_not_a_crash() -> None:
    text, client, _ = make()
    with pytest.raises(ModelError) as caught:
        text.complete(f"\ud800{PROMPT}")
    assert caught.value.reason == "bad_prompt"
    assert PROMPT not in str(caught.value)
    assert caught.value.__context__ is None
    assert client.responses.calls == []


@pytest.mark.parametrize(
    "error",
    [
        httpx2.HTTPError("x"),
        httpx2.InvalidURL("x"),
        httpx2.CookieConflict("x"),
        anyio.BrokenResourceError(),
        anyio.ClosedResourceError(),
    ],
    ids=lambda e: type(e).__name__,
)
def test_transport_error_openai_does_not_wrap_is_a_model_error(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """openai 3 wraps only httpx2.RequestError; every other transport error maps too."""

    def fail(_request: httpx2.Request) -> httpx2.Response:
        raise error

    def transport(**_: Any) -> httpx2.MockTransport:
        return httpx2.MockTransport(fail)

    monkeypatch.setattr("httpx2._client.HTTPTransport", transport)
    with pytest.raises(ModelError) as caught:
        real({}).complete(PROMPT)
    assert caught.value.args[0] == "sdk_error"
