"""Privacy and observability of the advisor: no socket unasked, no secret in a record.

The key and a marker placed in a source file are secrets. They may reach the
request (the marker must, to be useful) but never a log, the telemetry store
or a line of stderr, whichever way the run ends.
"""

from __future__ import annotations

import json
import socket
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from oo_ratchet.__main__ import main as dispatch
from tests.goal.fake_openai import FakeOpenAi
from tests.goal.propose_support import KEY, MARKER, Propose, plan_reply
from tests.layers_repo import LayersRepo

PROPOSAL = "oo-ratchet.goal.proposal"
ALLOWED = {"outcome", "provider", "duration_ms", "steps"}


def leaks(home: Path) -> list[str]:
    """Return the files under ``home`` that hold the key or the marker."""
    found = []
    for path in home.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            if KEY.encode() in data or MARKER.encode() in data:
                found.append(str(path.relative_to(home)))
    return found


def events(home: Path) -> list[tuple[str, dict[str, Any]]]:
    """Return every telemetry event as its name and attributes."""
    db = home / ".punt-labs" / "oo-ratchet" / "telemetry.db"
    conn = sqlite3.connect(db)
    try:
        rows = conn.execute("SELECT name, attributes FROM spans").fetchall()
    finally:
        conn.close()
    return [(str(name), json.loads(attrs)) for name, attrs in rows]


@pytest.fixture
def no_sockets(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_a: object, **_k: object) -> None:
        pytest.fail("a socket was opened")

    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.mark.usefixtures("propose", "no_sockets")
def test_goal_without_propose_opens_no_socket(
    repo: LayersRepo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    src = str(repo.root / "src" / "app")
    assert dispatch(["goal", "show", src]) in (0, 1)
    cause = "layers:edge:kernel:app.service"
    assert dispatch(["goal", "show", src, "--cause", cause]) in (0, 1)
    assert dispatch(["goal", "show", src, "--json", "--all"]) in (0, 1)


@pytest.mark.parametrize("llm", ["enabled = false\n", ""])
@pytest.mark.usefixtures("no_sockets")
def test_a_refused_propose_opens_no_socket(
    propose: Propose, monkeypatch: pytest.MonkeyPatch, llm: str
) -> None:
    propose.configure(llm)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert propose.run()[0] == 2
    assert propose.run("--dry-run-prompt")[0] == 2


@pytest.mark.usefixtures("no_sockets")
def test_dry_run_sends_nothing_even_with_the_key_set(
    propose: Propose, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    code, out, _ = propose.run("--dry-run-prompt")
    assert code == 0
    assert MARKER in out  # the user sees exactly what would leave


@pytest.mark.parametrize(
    "reply",
    [
        plan_reply("src/app/kernel.py"),
        plan_reply("../outside.py"),
        "not json",
        401,
        500,
    ],
    ids=["accepted", "outside-path", "unparseable", "http-401", "http-500"],
)
def test_no_secret_reaches_a_log_stderr_or_the_telemetry_store(
    propose: Propose, fake: FakeOpenAi, private_home: Path, reply: str | int
) -> None:
    fake.script(reply, reply)
    _, _, err = propose.run()
    assert KEY not in err
    assert MARKER not in err
    assert leaks(private_home) == []


@pytest.mark.usefixtures("fake")
def test_the_proposal_event_carries_only_the_allowlisted_attributes(
    propose: Propose, private_home: Path
) -> None:
    propose.run()
    (proposal,) = [a for n, a in events(private_home) if n == PROPOSAL]
    assert set(proposal) == ALLOWED
    assert (proposal["outcome"], proposal["provider"], proposal["steps"]) == (
        "planned",
        "openai",
        1,
    )
    assert proposal["duration_ms"] >= 0


def test_a_rejected_plan_is_an_event_with_no_steps(
    propose: Propose, fake: FakeOpenAi, private_home: Path
) -> None:
    fake.script(plan_reply("../outside.py"))
    propose.run()
    (proposal,) = [a for n, a in events(private_home) if n == PROPOSAL]
    assert (proposal["outcome"], proposal["steps"]) == ("rejected-path", 0)


def test_a_model_error_is_an_event(
    propose: Propose, fake: FakeOpenAi, private_home: Path
) -> None:
    fake.script(401)
    propose.run()
    (proposal,) = [a for n, a in events(private_home) if n == PROPOSAL]
    assert proposal["outcome"] == "model-error"


@pytest.mark.usefixtures("propose")
def test_a_run_that_asks_for_nothing_records_no_proposal_event(
    private_home: Path, repo: LayersRepo
) -> None:
    dispatch(["goal", "show", str(repo.root / "src" / "app")])
    assert [n for n, _ in events(private_home) if n == PROPOSAL] == []
