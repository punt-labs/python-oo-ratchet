"""``goal propose`` asks a model about shortlisted code smells, end to end.

The real adapter and SDK run against a loopback server; nothing is mocked
between the command line and the socket.
"""

from __future__ import annotations

import json

import pytest

from oo_ratchet.__main__ import main as dispatch
from tests.goal.fake_openai import FakeOpenAi
from tests.goal.propose_support import CAUSE, Propose, plan_reply
from tests.layers_repo import PYPROJECT, LayersRepo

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


def record(repo: LayersRepo, rule: str, path: str, symbol: str, more: str = "") -> None:
    """Add one ``reviewed`` record to the sandbox's pyproject.toml."""
    body = (repo.root / "pyproject.toml").read_text()
    if "goal.design-advisory]" not in body:
        body += "\n[tool.oo-ratchet.goal.design-advisory]\nallow = 9\n"
    body += (
        "\n[[tool.oo-ratchet.goal.design-advisory.reviewed]]\n"
        f'rule = "{rule}"\npath = "{path}"\nsymbol = "{symbol}"\n'
        f'reason = "the name is right here"\n{more}'
    )
    repo.write("pyproject.toml", body)


def listed(propose: Propose) -> list[str]:
    """Return the symbols ``--shortlist`` prints."""
    _, out, _ = propose.whole("--shortlist", "--json")
    return [c["symbol"] for c in json.loads(out)["shortlist"]]


def test_a_reviewed_place_is_left_out_and_the_next_moves_up(
    propose: Propose, repo: LayersRepo
) -> None:
    body = "".join(
        f"def load_{n:02}(path):\n    data = path\n    return data\n" for n in range(16)
    )
    repo.write("src/app/service.py", body)
    assert "load_15.data" not in listed(propose)
    record(repo, "Mysterious Name", "src/app/service.py", "load_00.data")
    after = listed(propose)
    assert "load_00.data" not in after
    assert "load_15.data" in after


SENDERS = """\
class Mailer:
    def send(self, text): ...


class Pager:
    def transmit(self, text): ...


def notify(by: Mailer | Pager): ...
"""


@pytest.mark.parametrize(
    ("rule", "source", "symbol"),
    [
        ("Mysterious Name", SMELLY, "load.data"),
        ("Alternative Classes with Different Interfaces", SENDERS, "Mailer / Pager"),
    ],
)
def test_a_detail_does_not_stop_a_record_of_a_smell_other_than_comments(
    propose: Propose, repo: LayersRepo, rule: str, source: str, symbol: str
) -> None:
    repo.write("src/app/service.py", source)
    assert symbol in listed(propose)
    record(repo, rule, "src/app/service.py", symbol, 'detail = "a note"\n')
    assert symbol not in listed(propose)


def test_two_records_of_one_name_are_twice_whatever_their_details(
    smelly: Propose, repo: LayersRepo
) -> None:
    for detail in ("one", "two"):
        more = f'detail = "{detail}"\n'
        record(repo, "Mysterious Name", "src/app/service.py", "load.data", more)
    code, _, err = smelly.whole("--shortlist")
    assert code == 2
    assert "is recorded twice" in err


@pytest.mark.usefixtures("fake")
@pytest.mark.parametrize("goal", ["", "[tool.oo-ratchet.goal]\n"])
def test_the_shortlist_refuses_a_missing_or_empty_goal_as_propose_does(
    smelly: Propose, repo: LayersRepo, goal: str
) -> None:
    repo.write("pyproject.toml", f"{PYPROJECT}\n{goal}")
    code, out, err = smelly.whole("--shortlist")
    other_code, _, other_err = smelly.whole("--dry-run-prompt")
    assert (code, err) == (other_code, other_err)
    assert code == 2
    assert out == ""


def test_a_reviewed_place_is_not_sent(
    smelly: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    record(repo, "Mysterious Name", "src/app/service.py", "load.data")
    code, _, _ = smelly.whole()
    assert code == 0
    assert len(fake.requests) == 2


def test_another_smell_of_the_same_symbol_is_still_shortlisted(
    smelly: Propose, repo: LayersRepo
) -> None:
    record(repo, "Comments", "src/app/service.py", "load.data")
    assert listed(smelly) == ["load.data"]


def test_a_detail_leaves_out_the_one_comment_it_names(
    propose: Propose, repo: LayersRepo
) -> None:
    body = (
        "def load(path):\n    # first\n    # a\n    # b\n    path = 1\n\n"
        "    # second\n    # c\n    # d\n    return path\n"
    )
    repo.write("src/app/service.py", body)
    detail = 'detail = "# first"\n'
    record(repo, "Comments", "src/app/service.py", "load", detail)
    _, out, _ = propose.whole("--shortlist")
    assert "src/app/service.py:7" in out
    assert "src/app/service.py:2" not in out


@pytest.mark.usefixtures("smelly")
def test_goal_show_accepts_a_smell_record_and_does_not_count_it(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    record(repo, "Mysterious Name", "src/app/service.py", "load.data")
    capsys.readouterr()
    code = dispatch(["goal", "show", str(repo.root / "src" / "app"), "--json"])
    captured = capsys.readouterr()
    assert captured.err == ""
    assert code in (0, 1)
    checks = json.loads(captured.out)["targets"]
    assert [c["reviewed"] for c in checks if c["check"] == "design-advisory"] == [0]


@pytest.mark.usefixtures("smelly")
def test_a_smell_record_of_a_missing_file_is_reported(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    record(repo, "Mysterious Name", "src/app/gone.py", "load.data")
    capsys.readouterr()
    assert dispatch(["goal", "show", str(repo.root / "src" / "app")]) == 2
    assert "src/app/gone.py, which is no file" in capsys.readouterr().err


def commented(repo: LayersRepo, comment: str) -> None:
    """Write a service whose one function holds a long comment."""
    body = f"def load(path):\n    {comment}\n    # a\n    # b\n    return path\n"
    repo.write("src/app/service.py", body)


@pytest.mark.parametrize(
    ("comment", "detail"),
    [
        ("# " + "w" * 300, "# " + "w" * 300),
        ("# first; measured 3", "# first; measured 4"),
    ],
)
def test_a_detail_matches_a_long_or_a_measured_line(
    propose: Propose, repo: LayersRepo, comment: str, detail: str
) -> None:
    commented(repo, comment)
    assert listed(propose) == ["load"]
    record(repo, "Comments", "src/app/service.py", "load", f'detail = "{detail}"\n')
    assert listed(propose) == []


def two_long_places(propose: Propose, repo: LayersRepo, limit: str) -> None:
    """Leave no gap and two long places to judge, under ``limit``."""
    body = "".join(
        f"def load_{n}(path):\n    data = path\n" + f"    path = '{'p' * 140}'\n" * 15
        for n in range(2)
    )
    propose.configure(limit)
    repo.write("src/app/kernel.py", "")
    repo.write("src/app/service.py", body)


def smell_bytes(propose: Propose) -> int:
    """Return the size of the whole smell request, from a dry run."""
    _, out, _ = propose.whole("--dry-run-prompt", "--json")
    return int(json.loads(out)["smells"]["prompt_bytes"])


def test_places_that_do_not_fit_are_counted(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    two_long_places(propose, repo, "")
    limit = f"max-prompt-bytes = {smell_bytes(propose) - 100}\n"
    two_long_places(propose, repo, limit)
    note = "[1 place(s) left out to fit the limit]"
    _, dry, _ = propose.whole("--dry-run-prompt")
    _, dry_json, _ = propose.whole("--dry-run-prompt", "--json")
    fake.script('{"smells": []}')
    _, judged, _ = propose.whole()
    assert note in dry
    assert json.loads(dry_json)["smells"]["left_out"] == 1
    assert note in judged


@pytest.mark.usefixtures("fake")
def test_a_dry_run_exits_1_when_no_place_fits(
    propose: Propose, repo: LayersRepo
) -> None:
    two_long_places(propose, repo, "max-prompt-bytes = 1500\n")
    code, out, err = propose.whole("--dry-run-prompt")
    assert code == 1, err
    assert "No smell review: no candidate fits" in out


def test_a_dry_run_with_no_key_exits_2_and_names_it(
    propose: Propose, repo: LayersRepo
) -> None:
    two_long_places(propose, repo, "max-prompt-bytes = 1500\n")
    code, out, err = propose.whole("--dry-run-prompt")
    assert code == 2
    assert "OPENAI_API_KEY is not set: the advisor sends nothing without it" in err
    assert out == ""


@pytest.mark.parametrize("args", [("--shortlist",), (), ("--dry-run-prompt",)])
def test_a_smell_record_of_a_missing_file_stops_propose(
    smelly: Propose, fake: FakeOpenAi, repo: LayersRepo, args: tuple[str, ...]
) -> None:
    record(repo, "Mysterious Name", "src/app/gone.py", "load.data")
    code, _, err = smelly.whole(*args)
    assert code == 2
    assert "src/app/gone.py, which is no file" in err
    assert fake.requests == []


def test_a_file_that_does_not_parse_is_logged_once(
    smelly: Propose, repo: LayersRepo, caplog: pytest.LogCaptureFixture
) -> None:
    repo.write("src/app/broken.py", "def (:\n")
    _, _, err = smelly.whole("--shortlist")
    assert (err + caplog.text).count("broken.py") >= 1
    assert err.count("broken.py") == 1
