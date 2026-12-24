"""``goal propose`` with no cause: the model sees every finding and picks what is next.

Two requests are made. The first carries every problem the analysis found, the
allowance of each check and the ring of each module, and asks which step (or at
most three) comes next. The second carries the source of the modules those steps
involve and asks for the plan. The real adapter and SDK run against a loopback
server; nothing is mocked between the command line and the socket.
"""

from __future__ import annotations

import json

import pytest

from tests.goal.fake_openai import FakeOpenAi
from tests.goal.propose_support import CAUSE, KEY, MARKER, Propose, plan_reply
from tests.layers_repo import PYPROJECT, LayersRepo

TOLERATED = "[tool.oo-ratchet.goal.suppressions]\nallow = 5\n"


def choice(
    *causes: str, why: str = "the structural problem first", read: str = ""
) -> str:
    """Return a first-call reply: one step that clears ``causes``."""
    step = {"causes": list(causes), "why": why, "read": [read] if read else []}
    return json.dumps({"steps": [step]})


@pytest.fixture
def next_fake(fake: FakeOpenAi) -> FakeOpenAi:
    fake.script(choice(CAUSE), plan_reply("src/app/kernel.py"))
    return fake


def test_two_requests_are_made_and_the_next_steps_are_printed(
    propose: Propose, next_fake: FakeOpenAi
) -> None:
    code, out, _ = propose.whole()
    assert code == 0
    assert out.startswith("Next steps: cut the kernel edge")
    assert "1. src/app/kernel.py" in out
    first, second = next_fake.requests
    assert "Choose the next step" in first["input"]
    assert "Plan the fix for one cause" in second["input"]
    assert first["store"] is False
    assert second["store"] is False


def test_the_first_request_holds_every_finding_but_no_source(
    propose: Propose, next_fake: FakeOpenAi, repo: LayersRepo
) -> None:
    """Allowed and suppressed findings are in it too; the code is not."""
    body = f"{PYPROJECT}\n[tool.oo-ratchet.goal.layers]\nallow = 0\n\n{TOLERATED}"
    repo.write("pyproject.toml", body)
    repo.write("src/app/kernel.py", f"import app.service  # noqa: E501\n# {MARKER}\n")
    propose.whole()
    first = next_fake.requests[0]["input"]
    assert CAUSE in first
    assert '"check": "suppressions"' in first
    assert '"allowed": "5"' in first  # a check within its allowance is still listed
    assert "suppressions:" in first
    assert MARKER not in first
    assert KEY not in first


def test_the_second_request_carries_the_source_of_the_chosen_modules(
    propose: Propose, next_fake: FakeOpenAi
) -> None:
    propose.whole()
    assert MARKER in next_fake.requests[1]["input"]
    assert CAUSE in next_fake.requests[1]["input"]
    assert "the structural problem first" in next_fake.requests[1]["input"]


def test_a_file_the_model_asks_to_read_is_sent_in_the_second_request(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    repo.write("src/app/service.py", "SERVICE_MARKER_77 = 1\n")
    fake.script(choice(CAUSE, read="app.service"), plan_reply("src/app/kernel.py"))
    propose.whole()
    assert "SERVICE_MARKER_77" in fake.requests[1]["input"]


@pytest.mark.parametrize("read", ["../outside.py", "/etc/passwd", "a\\b.py", "x" * 300])
def test_an_unsafe_path_to_read_is_dropped_not_followed(
    propose: Propose, fake: FakeOpenAi, read: str
) -> None:
    fake.script(choice(CAUSE, read=read), plan_reply("src/app/kernel.py"))
    code, out, err = propose.whole()
    assert (code, "failed unexpectedly" in err) == (0, False)
    assert "1. src/app/kernel.py" in out


def test_at_most_eight_distinct_safe_reads_are_kept(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    """Unsafe and repeated names do not use up the eight."""
    for n in range(10):
        repo.write(f"src/app/extra{n}.py", f"EXTRA_MARKER_{n} = 1\n")
    reads = ["../x.py", *(f"app.extra{n // 2}" for n in range(20))]
    step = {"causes": [CAUSE], "why": "w", "read": reads}
    fake.script(json.dumps({"steps": [step]}), plan_reply("src/app/kernel.py"))
    propose.whole()
    sent = fake.requests[1]["input"]
    assert [n for n in range(10) if f"EXTRA_MARKER_{n}" in sent] == list(range(8))


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        "{}",
        json.dumps({"steps": []}),
        json.dumps({"steps": [{"causes": ["no:such:cause"], "why": "w", "read": []}]}),
        json.dumps({"steps": [{"causes": [], "why": "w", "read": []}]}),
        json.dumps({"steps": [{"causes": [CAUSE], "why": "w"}]}),
        json.dumps({"steps": [{"causes": [CAUSE], "why": "w", "read": [], "x": 1}]}),
        json.dumps({"steps": [{"causes": [CAUSE], "why": 3, "read": []}]}),
        json.dumps({"steps": [{"causes": [CAUSE], "why": "w", "read": []}] * 4}),
        '{"steps": [], "steps": []}',
    ],
)
def test_an_unusable_first_reply_is_no_plan_and_the_source_is_never_sent(
    propose: Propose, fake: FakeOpenAi, bad: str
) -> None:
    fake.script(bad, bad)
    code, out, _ = propose.whole()
    assert code == 1
    assert "bad_reply" in out
    assert len(fake.requests) == 2  # both attempts ask the first question again
    assert all(MARKER not in r["input"] for r in fake.requests)


def test_next_steps_that_name_pyproject_are_printed_and_succeed(
    propose: Propose, fake: FakeOpenAi
) -> None:
    fake.script(choice(CAUSE), plan_reply("pyproject.toml"))
    code, out, _ = propose.whole()
    assert code == 0
    assert "1. pyproject.toml" in out


def test_a_directory_step_is_refused_with_a_reason_that_is_true(
    propose: Propose, fake: FakeOpenAi
) -> None:
    fake.script(choice(CAUSE), plan_reply("tests/"))
    code, out, _ = propose.whole()
    assert code == 1
    assert "not a plain repo-relative file path" in out
    assert "trailing slash" in out
    assert "oo-ratchet goal show --next 3" in out
    assert "tests/" not in out  # the path from the reply is never shown


@pytest.mark.usefixtures("next_fake")
def test_json_output_is_one_object_with_no_cause(propose: Propose) -> None:
    code, out, _ = propose.whole("--json")
    document = json.loads(out)
    assert code == 0
    assert (document["outcome"], document["cause"]) == ("planned", None)
    assert document["plan"]["steps"][0]["file"] == "src/app/kernel.py"


def test_dry_run_shows_the_first_request_and_sends_nothing(
    propose: Propose, next_fake: FakeOpenAi
) -> None:
    code, out, _ = propose.whole("--dry-run-prompt")
    assert code == 0
    body = json.loads(out[out.index("{") : out.rindex("}") + 1])
    assert CAUSE in body["input"]
    assert MARKER not in body["input"]
    assert next_fake.requests == []


def test_dry_run_json_names_the_whole_goal(
    propose: Propose, next_fake: FakeOpenAi
) -> None:
    code, out, _ = propose.whole("--dry-run-prompt", "--json")
    document = json.loads(out)
    assert (code, document["cause"], document["sent"]) == (0, "next-steps", False)
    assert next_fake.requests == []


def test_a_survey_over_the_limit_leaves_out_the_least_important_causes(
    propose: Propose, next_fake: FakeOpenAi
) -> None:
    propose.configure("max-prompt-bytes = 2200\n")
    propose.whole()
    first = next_fake.requests[0]["input"]
    assert len(first.encode()) <= 2200
    assert CAUSE in first  # the most important cause is kept


def test_nothing_found_means_nothing_to_ask(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    repo.write("src/app/kernel.py", "")
    code, out, _ = propose.whole()
    assert code == 0
    assert "nothing to propose" in out.lower()
    assert fake.requests == []


def test_the_key_and_enabled_still_gate_the_whole_goal_mode(
    propose: Propose, fake: FakeOpenAi, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY")
    assert propose.whole()[0] == 2
    propose.configure("enabled = false\n")
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert propose.whole()[0] == 2
    assert fake.requests == []


def test_a_survey_that_cannot_fit_even_with_no_causes_is_refused_before_any_call(
    propose: Propose, fake: FakeOpenAi
) -> None:
    """The live request obeys the limit exactly as the dry run does."""
    propose.configure("max-prompt-bytes = 300\n")
    code, _, err = propose.whole()
    assert code == 2
    assert "limit of 300" in err
    assert fake.requests == []


def test_a_cause_left_out_of_the_survey_cannot_be_chosen(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    body = f"{PYPROJECT}\n[tool.oo-ratchet.goal.layers]\nallow = 0\n\n{TOLERATED}"
    repo.write("pyproject.toml", body)
    repo.write("src/app/kernel.py", "import app.service  # noqa: E501\n")
    _, whole, _ = propose.whole("--dry-run-prompt", "--json")
    full = json.loads(whole)
    left_out = next(
        line.split('"id": "')[1].split('"')[0]
        for line in full["request"]["input"].splitlines()
        if '"id": "suppressions:' in line
    )
    repo.write(
        "pyproject.toml",
        body
        + "\n[tool.oo-ratchet.goal.llm]\n"
        + f"max-prompt-bytes = {full['prompt_bytes'] - 1}\n",
    )
    fake.script(choice(left_out), plan_reply("src/app/kernel.py"))
    code, out, _ = propose.whole()
    assert left_out not in fake.requests[0]["input"]
    assert (code, "bad_reply" in out) == (1, True)


def test_the_plan_request_asks_for_a_predicted_impact_on_the_score(
    propose: Propose, next_fake: FakeOpenAi
) -> None:
    propose.whole()
    plan_request = next_fake.requests[1]["input"]
    assert "Predicted impact on the score" in plan_request
    asked = plan_request.split("Predicted impact on the score")[1][:200]
    assert "prediction, not a measurement" in asked


def test_the_one_cause_plan_asks_for_it_too(propose: Propose, fake: FakeOpenAi) -> None:
    propose.run()
    assert "Predicted impact on the score" in fake.requests[0]["input"]
