"""``oo-ratchet goal propose``: the plan, the refusals and the dry run, end to end.

The real adapter and the real OpenAI SDK run against a loopback server that
answers like the Responses API, so nothing is mocked between the command line
and the socket.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main as dispatch
from tests.goal.fake_openai import FakeOpenAi
from tests.goal.propose_support import CAUSE, GOAL, KEY, MARKER, Propose, plan_reply
from tests.layers_repo import PYPROJECT, LayersRepo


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
    assert "named a file the gates protect" in out
    assert "oo-ratchet goal show --next 3" in out
    assert "pyproject.toml" not in out  # the path from the reply is never shown


def test_the_request_tells_the_model_which_paths_it_may_not_name(
    propose: Propose, fake: FakeOpenAi
) -> None:
    propose.run()
    (request,) = fake.requests
    for path in ("pyproject.toml", "Makefile", ".punt-labs/oo-ratchet/**"):
        assert f'"{path}"' in request["input"]


def test_a_configured_protected_path_is_named_beside_the_defaults(
    propose: Propose, fake: FakeOpenAi
) -> None:
    propose.configure('protected = ["docs/keep.md"]\n')
    propose.run()
    (request,) = fake.requests
    assert '"docs/keep.md"' in request["input"]
    assert '"Makefile"' in request["input"]  # a setting only adds to the defaults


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


def test_a_relative_source_path_works(propose: Propose, fake: FakeOpenAi) -> None:
    """The sandbox is the working directory, as it is when a user types the command."""
    code, _, _ = propose.run_relative()
    assert code == 0
    assert MARKER in fake.requests[0]["input"]


def test_json_nothing_to_propose_is_one_object(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    repo.write("src/app/kernel.py", "")
    code, out, _ = propose.whole("--json")
    document = json.loads(out)
    assert code == 0
    assert (document["outcome"], document["cause"]) == ("nothing-to-propose", None)


def test_json_dry_run_is_one_object_and_sends_nothing(
    propose: Propose, fake: FakeOpenAi
) -> None:
    code, out, _ = propose.run("--dry-run-prompt", "--json")
    document = json.loads(out)
    assert code == 0
    assert document["sent"] is False
    assert document["prompt_bytes"] > 0
    assert document["cause"] == "layers:edge:kernel:app.service"
    assert MARKER in document["request"]["input"]
    assert fake.requests == []


def test_the_dry_run_shows_only_what_is_sent(
    propose: Propose, fake: FakeOpenAi
) -> None:
    """``timeout`` is an SDK option, not a field of the request body."""
    _, out, _ = propose.run("--dry-run-prompt")
    body = json.loads(out[out.index("{") : out.rindex("}") + 1])
    assert "timeout" not in body
    assert set(body) == {"input", "model", "store", "text"}


def test_a_cleared_cause_names_itself_in_the_message(
    propose: Propose, fake: FakeOpenAi
) -> None:
    code, out, _ = propose.run("--cause", "layers:edge:kernel:gone")
    assert code == 0
    assert "layers:edge:kernel:gone" in out
    assert fake.requests == []


def test_a_symlinked_pyproject_keeps_the_project_directory(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo, tmp_path: Path
) -> None:
    real = tmp_path / "elsewhere" / "pyproject.toml"
    real.parent.mkdir()
    real.write_text((repo.root / "pyproject.toml").read_text())
    (repo.root / "pyproject.toml").unlink()
    (repo.root / "pyproject.toml").symlink_to(real)
    code, _, err = propose.run()
    assert (code, err.count("Traceback")) == (0, 0)
    assert MARKER in fake.requests[0]["input"]


def test_a_symlink_to_a_file_outside_the_project_is_not_an_unexpected_error(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.py"
    outside.write_text("OUTSIDE_SECRET_MARKER = 1\n")
    (repo.root / "src" / "app" / "link.py").symlink_to(outside)
    code, _, err = propose.run()
    assert "failed unexpectedly" not in err
    assert code == 0
    assert "OUTSIDE_SECRET_MARKER" not in fake.requests[0]["input"]


def test_fallback_advice_names_the_source_that_was_scanned(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo
) -> None:
    """A cause with no fixed advice says how to reproduce the scan, not ``<src>``."""
    body = f"{PYPROJECT}\n[tool.oo-ratchet.goal.suppressions]\nallow = 0\n"
    repo.write("pyproject.toml", body)
    repo.write("src/app/kernel.py", "x = 1  # noqa: E501\n")
    code, _, _ = propose.run_relative("--cause", "suppressions:src/app/kernel.py")
    assert code == 0
    prompt = fake.requests[0]["input"]
    assert "<src>" not in prompt
    assert "oo-ratchet suppressions" in prompt
    assert "src/app" in prompt


def test_proposing_from_the_current_directory_finds_the_package_source(
    propose: Propose,
    fake: FakeOpenAi,
    repo: LayersRepo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(repo.root / "src" / "app")
    code = dispatch(["goal", "propose", ".", "--cause", CAUSE])
    assert code == 0
    assert MARKER in fake.requests[0]["input"]


def test_a_source_path_through_a_symlinked_checkout_finds_the_source(
    propose: Propose, fake: FakeOpenAi, repo: LayersRepo, tmp_path: Path
) -> None:
    link = tmp_path / "checkout-link"
    link.symlink_to(repo.root, target_is_directory=True)
    code = dispatch(["goal", "propose", str(link / "src" / "app"), "--cause", CAUSE])
    assert code == 0
    assert MARKER in fake.requests[0]["input"]
