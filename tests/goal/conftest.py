"""Fixtures for the advisor tests: a configured sandbox and a fake OpenAI server."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.goal.fake_openai import FakeOpenAi
from tests.goal.propose_support import KEY, Propose, plan_reply
from tests.layers_repo import LayersRepo


@pytest.fixture
def _no_ambient_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Take away the developer's key, so a test passes only with the one it sets."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


@pytest.fixture
def propose(
    _no_ambient_key: None, repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> Propose:
    helper = Propose(repo, capsys)
    helper.configure()
    return helper


@pytest.fixture
def fake(
    _no_ambient_key: None, monkeypatch: pytest.MonkeyPatch
) -> Iterator[FakeOpenAi]:
    server = FakeOpenAi(plan_reply("src/app/kernel.py"))
    with server.serving():
        monkeypatch.setenv("OPENAI_API_KEY", KEY)
        monkeypatch.setenv("OO_RATCHET_LLM_BASE_URL", server.base_url)
        yield server
