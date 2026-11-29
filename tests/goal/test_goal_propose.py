"""``oo-ratchet goal propose``: the plan, the refusals and the dry run, end to end.

The real adapter and the real OpenAI SDK run against a loopback server that
answers like the Responses API, so nothing is mocked between the command line
and the socket.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Self

import pytest

from oo_ratchet.__main__ import main as dispatch
from tests.goal.fake_openai import FakeOpenAi
from tests.layers_repo import PYPROJECT, LayersRepo

GOAL = "[tool.oo-ratchet.goal.layers]\nallow = 0\n"
KEY = "sk-test-not-a-real-key"
MARKER = "KERNEL_SOURCE_MARKER_91"


def plan_reply(*files: str) -> str:
    """Return a model reply with one step per file."""
    steps = [
        {"file": f, "change": f"edit {f}", "why": "to cut the edge"} for f in files
    ]
    return json.dumps({"steps": steps, "summary": "cut the kernel edge"})


class Propose:
    """Run ``goal propose`` through the real dispatcher and capture both streams."""

    _repo: LayersRepo
    _out: pytest.CaptureFixture[str]

    def __new__(cls, repo: LayersRepo, out: pytest.CaptureFixture[str]) -> Self:
        self = super().__new__(cls)
        self._repo = repo
        self._out = out
        return self

    def configure(self, llm: str = "") -> None:
        """Write a goal target and the ``llm`` table ``llm``."""
        body = f"{PYPROJECT}\n{GOAL}\n[tool.oo-ratchet.goal.llm]\n{llm}"
        self._repo.write("pyproject.toml", body)
        self._repo.write("src/app/kernel.py", f"import app.service\n# {MARKER}\n")

    def run(self, *args: str) -> tuple[int, str, str]:
        """Return the exit code, stdout and stderr of ``goal propose``."""
        self._out.readouterr()
        code = dispatch(
            ["goal", "propose", str(self._repo.root / "src" / "app"), *args]
        )
        captured = self._out.readouterr()
        return code, captured.out, captured.err


@pytest.fixture
def propose(repo: LayersRepo, capsys: pytest.CaptureFixture[str]) -> Propose:
    helper = Propose(repo, capsys)
    helper.configure()
    return helper


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeOpenAi]:
    server = FakeOpenAi(plan_reply("src/app/kernel.py"))
    with server.serving():
        monkeypatch.setenv("OPENAI_API_KEY", KEY)
        monkeypatch.setenv("OO_RATCHET_LLM_BASE_URL", server.base_url)
        yield server


def test_propose_prints_a_numbered_plan_and_asks_once(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    before = repo.root.joinpath("src/app/kernel.py").read_text()
    code, out, _ = propose.run()
    assert code == 0
    assert "1. src/app/kernel.py" in out
    assert "edit src/app/kernel.py" in out
    assert "cut the kernel edge" in out
    (request,) = fake.requests
    assert request["store"] is False
    assert "layers:edge:kernel:app.service" in request["input"]
    assert MARKER in request["input"]  # the cause's file text reached the prompt
    assert repo.root.joinpath("src/app/kernel.py").read_text() == before


def test_propose_json_is_one_object(propose: Propose, fake: FakeOpenAi) -> None:
    code, out, _ = propose.run("--json")
    document = json.loads(out)
    assert code == 0
    assert document["outcome"] == "planned"
    assert document["cause"] == "layers:edge:kernel:app.service"
    assert document["plan"]["steps"][0]["file"] == "src/app/kernel.py"
    assert document["plan"]["summary"] == "cut the kernel edge"


def test_the_key_is_never_printed(propose: Propose, fake: FakeOpenAi) -> None:
    _, out, err = propose.run("--dry-run-prompt")
    assert KEY not in out + err


def test_the_effort_setting_reaches_the_request(
    propose: Propose, fake: FakeOpenAi
) -> None:
    propose.configure('effort = "low"\n')
    propose.run()
    assert fake.requests[0]["reasoning"] == {"effort": "low"}


def test_a_missing_key_is_refused_before_any_request(
    propose: Propose, fake: FakeOpenAi, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY")
    code, out, err = propose.run()
    assert code == 2
    assert "OPENAI_API_KEY is not set" in err
    assert out == ""
    assert fake.requests == []


def test_the_key_variable_is_the_one_the_setting_names(
    propose: Propose, fake: FakeOpenAi, monkeypatch: pytest.MonkeyPatch
) -> None:
    propose.configure('api-key-env = "MY_ADVISOR_KEY"\n')
    code, _, err = propose.run()
    assert (code, "MY_ADVISOR_KEY is not set" in err) == (2, True)
    monkeypatch.setenv("MY_ADVISOR_KEY", KEY)
    assert propose.run()[0] == 0


def test_a_disabled_advisor_is_refused_before_any_request(
    propose: Propose, fake: FakeOpenAi
) -> None:
    propose.configure("enabled = false\n")
    code, _, err = propose.run()
    assert code == 2
    assert "enabled = false" in err
    assert fake.requests == []


def test_a_prompt_over_the_limit_is_refused_with_both_numbers(
    propose: Propose, fake: FakeOpenAi
) -> None:
    propose.configure("max-prompt-bytes = 100\n")
    code, out, err = propose.run()
    assert code == 2
    assert "limit of 100" in err
    assert out == ""
    assert fake.requests == []


def test_dry_run_prints_the_request_and_sends_nothing(
    propose: Propose, fake: FakeOpenAi
) -> None:
    code, out, _ = propose.run("--dry-run-prompt")
    assert code == 0
    body = json.loads(out[out.index("{") : out.rindex("}") + 1])
    assert body["store"] is False
    assert MARKER in body["input"]
    assert "bytes" in out
    assert fake.requests == []


def test_dry_run_needs_the_key_and_the_consent(
    propose: Propose, fake: FakeOpenAi, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY")
    code, out, err = propose.run("--dry-run-prompt")
    assert (code, out) == (2, "")
    assert "OPENAI_API_KEY is not set" in err
    propose.configure("enabled = false\n")
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    assert propose.run("--dry-run-prompt")[0] == 2


def test_dry_run_over_the_limit_prints_no_body(
    propose: Propose, fake: FakeOpenAi
) -> None:
    propose.configure("max-prompt-bytes = 100\n")
    code, out, err = propose.run("--dry-run-prompt")
    assert (code, out) == (2, "")
    assert "limit of 100" in err
    assert MARKER not in err


def test_dry_run_is_only_a_modifier_of_propose(
    repo: LayersRepo, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.write("pyproject.toml", f"{PYPROJECT}\n{GOAL}")
    src = str(repo.root / "src" / "app")
    with pytest.raises(SystemExit) as stopped:
        dispatch(["goal", "show", src, "--dry-run-prompt"])
    assert stopped.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        "{}",
        '{"steps": [], "summary": "s", "extra": 1}',
    ],
)
def test_an_unusable_reply_is_no_plan_and_exit_1(
    propose: Propose, fake: FakeOpenAi, bad: str
) -> None:
    fake.script(bad, bad)
    code, out, err = propose.run()
    assert code == 1
    assert "1. " not in out
    assert "bad_reply" in out + err
    assert len(fake.requests) == 2  # the second attempt


def test_a_protected_path_is_no_plan_and_exit_1(
    propose: Propose, fake: FakeOpenAi
) -> None:
    fake.script(plan_reply("pyproject.toml"))
    code, out, err = propose.run()
    assert code == 1
    assert "protected-path" in out + err
    assert "1. " not in out


def test_an_unknown_cause_is_refused(propose: Propose, fake: FakeOpenAi) -> None:
    code, _, err = propose.run("--cause", "layers:edge:nope:x")
    assert code == 2
    assert fake.requests == []
    assert err


def test_a_named_cause_is_the_one_asked_about(
    propose: Propose, fake: FakeOpenAi
) -> None:
    code, _, _ = propose.run("--cause", "layers:edge:kernel:app.service")
    assert code == 0
    assert "layers:edge:kernel:app.service" in fake.requests[0]["input"]


def test_a_met_goal_has_nothing_to_propose(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    repo.write("src/app/kernel.py", "")
    code, out, _ = propose.run()
    assert code == 0
    assert "nothing to propose" in out.lower()
    assert fake.requests == []


def test_propose_leaves_the_work_tree_byte_identical(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    def snapshot() -> dict[str, bytes]:
        files = (p for p in Path(repo.root).rglob("*") if p.is_file())
        return {str(p): p.read_bytes() for p in files if ".git" not in p.parts}

    before = snapshot()
    propose.run()
    assert snapshot() == before
