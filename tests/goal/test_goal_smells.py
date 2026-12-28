"""``goal propose`` asks a model about shortlisted code smells, end to end.

The real adapter and SDK run against a loopback server; nothing is mocked
between the command line and the socket.
"""

from __future__ import annotations

import json

import pytest

from tests.goal.fake_openai import FakeOpenAi
from tests.goal.propose_support import CAUSE, Propose, plan_reply
from tests.layers_repo import LayersRepo

SMELLY = """\
def load(path):
    data = path
    return data
"""
# A candidate's id is sent as a string, and the model echoes it as one.
VERDICT = json.dumps(
    {"smells": [{"id": "1", "reason": "says nothing", "change": "rename to rows"}]}
)


def choice() -> str:
    """Return a first-call reply: one step that clears the kernel edge."""
    return json.dumps({"steps": [{"causes": [CAUSE], "why": "w", "read": []}]})


@pytest.fixture
def smelly(propose: Propose, fake: FakeOpenAi, repo: LayersRepo) -> Propose:
    repo.write("src/app/service.py", SMELLY)
    fake.script(choice(), plan_reply("src/app/kernel.py"), VERDICT)
    return propose


def test_a_third_request_judges_the_shortlist_and_names_each_smell(
    smelly: Propose, fake: FakeOpenAi
) -> None:
    code, out, _ = smelly.whole()
    assert code == 0
    assert out.startswith("Next steps: cut the kernel edge")
    assert "1. Mysterious Name: load.data (src/app/service.py:2)" in out
    assert "Reason: says nothing" in out
    assert "Change: rename to rows" in out
    asked = fake.requests[2]["input"]
    assert '"symbol": "load.data"' in asked
    assert str(fake.requests[2]["input"]).count("/home/") == 0


def test_json_output_carries_the_findings(smelly: Propose) -> None:
    code, out, _ = smelly.whole("--json")
    (found,) = json.loads(out)["smells"]["findings"]
    assert code == 0
    assert (found["smell"], found["symbol"]) == ("Mysterious Name", "load.data")
    assert (found["reason"], found["change"]) == ("says nothing", "rename to rows")


def test_smells_are_judged_when_no_gap_is_left(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    repo.write("src/app/kernel.py", "")
    repo.write("src/app/service.py", SMELLY)
    fake.script(VERDICT)
    code, out, _ = propose.whole()
    assert code == 0
    assert "Nothing to propose" in out
    assert "load.data" in out
    assert len(fake.requests) == 1


def test_a_named_cause_asks_about_no_smell(smelly: Propose, fake: FakeOpenAi) -> None:
    fake.script(plan_reply("src/app/kernel.py"))
    _, out, _ = smelly.run()
    assert len(fake.requests) == 1
    assert "Code smells" not in out


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        "{}",
        json.dumps({"smells": [{"id": "9", "reason": "r", "change": "c"}]}),
        json.dumps({"smells": [{"id": 1, "reason": "r", "change": "c"}]}),
        json.dumps({"smells": [{"id": "1", "reason": " ", "change": "c"}]}),
        json.dumps({"smells": [{"id": "1", "reason": "r\x1b[2J", "change": "c"}]}),
        json.dumps({"smells": [{"id": "1", "reason": "r", "change": "c"}] * 2}),
    ],
)
def test_an_unusable_smell_reply_keeps_the_plan_and_exits_1(
    smelly: Propose, fake: FakeOpenAi, bad: str
) -> None:
    fake.script(choice(), plan_reply("src/app/kernel.py"), bad, bad)
    code, out, _ = smelly.whole()
    assert code == 1
    assert "1. src/app/kernel.py" in out
    assert "No smell review: bad_reply" in out


def test_an_empty_answer_is_a_review_that_found_nothing(
    smelly: Propose, fake: FakeOpenAi
) -> None:
    fake.script(choice(), plan_reply("src/app/kernel.py"), '{"smells": []}')
    code, out, _ = smelly.whole()
    assert code == 0
    assert "Code smells (0 of 1 shortlisted places" in out


def test_dry_run_shows_the_smell_request_too_and_sends_nothing(
    smelly: Propose, fake: FakeOpenAi
) -> None:
    code, out, _ = smelly.whole("--dry-run-prompt")
    assert code == 0
    assert "The smell request that would be sent" in out
    assert "load.data" in out
    assert fake.requests == []


def test_dry_run_json_holds_the_smell_request(smelly: Propose) -> None:
    _, out, _ = smelly.whole("--dry-run-prompt", "--json")
    assert "load.data" in json.loads(out)["smells"]["request"]["input"]


def test_the_shortlist_needs_no_key_and_asks_no_model(
    smelly: Propose, fake: FakeOpenAi, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY")
    code, out, _ = smelly.whole("--shortlist")
    assert code == 0
    assert "Mysterious Name: load.data (src/app/service.py:2)" in out
    assert fake.requests == []


def test_the_shortlist_in_json(smelly: Propose) -> None:
    _, out, _ = smelly.whole("--shortlist", "--json")
    document = json.loads(out)
    assert document["sent"] is False
    assert [c["symbol"] for c in document["shortlist"]] == ["load.data"]


@pytest.mark.parametrize("other", [("--cause", CAUSE), ("--dry-run-prompt",)])
def test_the_shortlist_refuses_an_option_it_would_ignore(
    smelly: Propose, other: tuple[str, ...]
) -> None:
    code, _, err = smelly.whole("--shortlist", *other)
    assert code == 2
    assert "--shortlist takes no" in err


def test_an_excluded_file_is_neither_shortlisted_nor_sent(
    smelly: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    repo.write("src/app/my_secret.py", SMELLY.replace("load", "load_hidden"))
    _, listed, _ = smelly.whole("--shortlist")
    smelly.whole()
    assert "load_hidden" not in listed
    assert "load_hidden" not in fake.requests[2]["input"]


def test_a_smell_request_that_cannot_fit_leaves_the_plan(
    smelly: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    long = "def load(path):\n    data = path\n" + "    path = path\n" * 40
    repo.write("src/app/service.py", long)
    _, out, _ = smelly.whole("--dry-run-prompt", "--json")
    survey = json.loads(out)["prompt_bytes"]
    smelly.configure(f"max-prompt-bytes = {max(survey, 1100)}\n")
    repo.write("src/app/service.py", long)
    code, out, _ = smelly.whole()
    assert code == 1
    assert "1. src/app/kernel.py" in out
    assert "No smell review: no candidate fits" in out
    assert len(fake.requests) == 2
