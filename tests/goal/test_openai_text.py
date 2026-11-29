"""OpenAiText against a fake SDK client: request shape, errors, no network."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oo_ratchet.core.adapters.openaitext import OpenAiText


@dataclass
class FakeReply:
    output_text: str


class FakeResponses:
    def __init__(self, reply: str = "planned") -> None:
        self.calls: list[dict[str, Any]] = []
        self.reply = reply

    def create(self, **kwargs: Any) -> FakeReply:
        self.calls.append(kwargs)
        return FakeReply(self.reply)


class FakeClient:
    def __init__(self) -> None:
        self.responses = FakeResponses()


def test_openai_text_sends_store_false() -> None:
    client = FakeClient()
    text = OpenAiText(
        model="gpt-x",
        env={"OPENAI_API_KEY": "sk-test"},
        client_factory=lambda key, base_url, timeout: client,
        timeout_seconds=7.0,
    )
    assert text.complete("hi") == "planned"
    (call,) = client.responses.calls
    assert call["store"] is False
    assert call["model"] == "gpt-x"
    assert call["input"] == "hi"
    assert call["timeout"] == 7.0
