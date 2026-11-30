"""Proposals: the plan loop over a scripted model; every bad reply is a refusal."""

from __future__ import annotations

import json
import logging
from typing import Self

import pytest

from oo_ratchet.core.application.modelplanner import ModelPlanner
from oo_ratchet.core.application.proposals import Proposals
from oo_ratchet.core.domain.causes import Cause
from oo_ratchet.core.domain.gaps import Gap
from oo_ratchet.core.domain.modelerror import ModelError
from oo_ratchet.core.domain.planlimits import PlanLimits
from oo_ratchet.core.domain.plans import PlanRefusedError
from tests.goal.scripted_model import MemoryFiles, ScriptedModel

CAUSE = Cause("oo:a.b", (Gap("oo", "size-cap", "a.b", "", 0, "a.b is 450 lines"),))


def reply(*files: str, summary: str = "done") -> str:
    """Return a model reply naming one step per file."""
    steps = [{"file": f, "change": f"edit {f}", "why": "because"} for f in files]
    return json.dumps({"steps": steps, "summary": summary})


class Events:
    """A ``ProposalSink`` that records what it was told."""

    _seen: list[tuple[str, int]]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._seen = []
        return self

    @property
    def seen(self) -> list[tuple[str, int]]:
        """Return each event as its outcome and step count."""
        return self._seen

    def proposed(self, outcome: str, steps: int, duration_ms: float) -> None:
        """Record one proposal."""
        assert duration_ms >= 0
        self._seen.append((outcome, steps))


def proposals(
    model: ScriptedModel,
    limits: PlanLimits | None = None,
    sink: Events | None = None,
    max_prompt_bytes: int = 60000,
) -> Proposals:
    """Return a ``Proposals`` over ``model`` and an empty source tree."""
    planner = ModelPlanner(model, MemoryFiles({}), max_prompt_bytes)
    return Proposals(planner, limits or PlanLimits(), sink)


def test_a_good_reply_is_a_plan_and_is_reported() -> None:
    sink = Events()
    done = proposals(ScriptedModel(reply("a/b.py")), sink=sink).run(CAUSE, "Split.")
    assert done.outcome == "planned"
    assert done.plan is not None
    assert [s.file for s in done.plan.steps] == ["a/b.py"]
    assert sink.seen == [("planned", 1)]


def test_an_unparseable_reply_is_retried_then_refused() -> None:
    model = ScriptedModel("not json", "{}")
    done = proposals(model, PlanLimits(attempts=2)).run(CAUSE, "Split.")
    assert (done.outcome, done.reason, done.plan) == (
        "rejected-reply",
        "bad_reply",
        None,
    )
    assert len(model.prompts) == 2


def test_a_retry_that_parses_is_a_plan() -> None:
    model = ScriptedModel("not json", reply("a/b.py"))
    done = proposals(model).run(CAUSE, "Split.")
    assert done.outcome == "planned"
    assert len(model.prompts) == 2


def test_attempts_bound_the_calls() -> None:
    model = ScriptedModel("x", "x", "x")
    proposals(model, PlanLimits(attempts=3)).run(CAUSE, "Split.")
    assert len(model.prompts) == 3


def test_a_model_error_is_refused_and_not_retried() -> None:
    model = ScriptedModel(ModelError("timeout"), reply("a/b.py"))
    sink = Events()
    done = proposals(model, sink=sink).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("model-error", "timeout")
    assert len(model.prompts) == 1
    assert sink.seen == [("model-error", 0)]


@pytest.mark.parametrize(
    "path",
    [
        "pyproject.toml",
        "Makefile",
        ".punt-labs/oo-ratchet/oo-baseline.json",
        ".punt-labs/oo-ratchet/oo-audit.jsonl",
        ".punt-labs/oo-ratchet/suppression-baseline.json",
        ".github/workflows/ci.yml",
        "sub/pyproject.toml",
        ".GITHUB/workflows/ci.yml",
        "PyProject.toml",
        ".git/hooks/pre-commit",
        "pyproject.toml.",
        "pyproject.toml ",
        "Makefile...",
        ".github /workflows/ci.yml",
        ".git",
        "sub/.git/config",
    ],
)
def test_a_protected_path_is_refused_and_not_retried(path: str) -> None:
    model = ScriptedModel(reply("a/b.py", path), reply("a/b.py"))
    done = proposals(model).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-protected", "protected-path")
    assert done.plan is None
    assert len(model.prompts) == 1


@pytest.mark.parametrize(
    "path",
    [
        "../x.py",
        "/etc/passwd",
        "a/../../x.py",
        "a\\..\\b.py",
        "a/",
        "C:/x.py",
    ],
)
def test_a_path_outside_the_repository_is_refused(path: str) -> None:
    done = proposals(ScriptedModel(reply(path))).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-protected", "outside-repo")


def test_a_refused_path_is_logged_by_kind_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        proposals(ScriptedModel(reply("pyproject.toml"))).run(CAUSE, "Split.")
    warned = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warned) == 1
    assert "protected-path" in warned[0].getMessage()
    assert "pyproject" not in caplog.text


def test_more_steps_than_the_limit_is_refused() -> None:
    files = [f"m{i}.py" for i in range(4)]
    done = proposals(ScriptedModel(reply(*files)), PlanLimits(max_steps=3)).run(
        CAUSE, "Split."
    )
    assert (done.outcome, done.reason) == ("rejected-reply", "too-many-steps")


def test_a_plan_with_no_steps_is_refused() -> None:
    done = proposals(ScriptedModel(reply())).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-reply", "no-steps")


def test_a_duplicate_step_spelled_with_a_dot_is_refused() -> None:
    done = proposals(ScriptedModel(reply("a/b.py", "a/./b.py"))).run(CAUSE, "Split.")
    assert done.outcome == "rejected-protected"
    assert done.reason == "outside-repo"


def test_a_duplicate_step_is_refused() -> None:
    done = proposals(ScriptedModel(reply("a/b.py", "a/b.py"))).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-reply", "duplicate-step")


@pytest.mark.parametrize("field", ["file", "change", "why"])
def test_a_blank_step_field_is_refused(field: str) -> None:
    step = {"file": "a/b.py", "change": "c", "why": "w", field: "  "}
    text = json.dumps({"steps": [step], "summary": "s"})
    done = proposals(ScriptedModel(text)).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-reply", "empty-step")


@pytest.mark.parametrize(
    "text",
    [
        '{"steps": [], "summary": "s", "extra": 1}',
        (
            '{"steps": [{"file": "a.py", "change": "c", "why": "w", "x": 1}],'
            ' "summary": "s"}'
        ),
        '{"steps": [{"file": "a.py", "change": "c", "why": "w"}]}',
        "[]",
        '{"steps": "nope", "summary": "s"}',
        '{"steps": [], "summary": 0, "summary": "s"}',
        (
            '{"steps": [{"file": "a.py", "file": "b.py", "change": "c", "why": "w"}],'
            ' "summary": "s"}'
        ),
    ],
)
def test_a_reply_of_the_wrong_shape_is_refused_as_unparseable(text: str) -> None:
    model = ScriptedModel(text, text)
    done = proposals(model).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-reply", "bad_reply")
    assert len(model.prompts) == 2


def test_an_oversize_prompt_is_refused_before_any_call() -> None:
    model = ScriptedModel(reply("a/b.py"))
    with pytest.raises(PlanRefusedError, match="over the limit"):
        proposals(model, max_prompt_bytes=10).run(CAUSE, "Split.")
    assert model.prompts == ()


@pytest.mark.parametrize(
    "error", [RuntimeError("x"), TypeError("x"), KeyError("x"), OSError("x")]
)
def test_a_failing_sink_does_not_change_the_result(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken:
        def proposed(self, outcome: str, steps: int, duration_ms: float) -> None:
            raise error

    planner = ModelPlanner(ScriptedModel(reply("a/b.py")), MemoryFiles({}))
    with caplog.at_level(logging.WARNING):
        done = Proposals(planner, PlanLimits(), Broken()).run(CAUSE, "Split.")
    assert done.outcome == "planned"
    assert type(error).__name__ in caplog.text


def test_the_limits_are_checked_when_they_are_built() -> None:
    with pytest.raises(ValueError, match="attempts"):
        PlanLimits(attempts=0)
    with pytest.raises(ValueError, match="max_steps"):
        PlanLimits(max_steps=0)


def test_a_file_that_only_starts_with_dot_git_is_not_protected() -> None:
    done = proposals(ScriptedModel(reply(".gitignore"))).run(CAUSE, "Split.")
    assert done.outcome == "planned"


@pytest.mark.parametrize(
    "bad",
    [
        "\x1b[2J",
        "\x1b]0;x\x07",
        "a\nb",
        "a\rb",
        "a\x00b",
        "a\u202eb",
        "a\ud83db",
        "a\u2028b",
    ],
    ids=["csi", "osc", "newline", "cr", "nul", "bidi", "lone-surrogate", "line-sep"],
)
@pytest.mark.parametrize("where", ["file", "change", "why", "summary"])
def test_control_text_anywhere_in_a_plan_is_refused(bad: str, where: str) -> None:
    fields = {"file": "a/b.py", "change": "c", "why": "w", "summary": "s"}
    fields[where] = fields[where] + bad
    step = {k: fields[k] for k in ("file", "change", "why")}
    text = json.dumps({"steps": [step], "summary": fields["summary"]})
    done = proposals(ScriptedModel(text)).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-reply", "control-character")


def test_a_configured_pattern_with_a_trailing_dot_still_protects_that_name() -> None:
    limits = PlanLimits(protected=("release.",))
    done = proposals(ScriptedModel(reply("release.")), limits).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-protected", "protected-path")


def test_a_configured_pattern_with_a_trailing_dot_protects_the_bare_name_too() -> None:
    limits = PlanLimits(protected=("release.", "notes ", "Dir./**"))
    for path in ("release", "notes", "dir/x.py"):
        done = proposals(ScriptedModel(reply(path)), limits).run(CAUSE, "Split.")
        assert (done.outcome, done.reason) == ("rejected-protected", "protected-path")


def test_several_steps_may_change_one_file() -> None:
    """A real plan edits a file for more than one reason; only a repeat is junk."""
    steps = [
        {"file": "a/b.py", "change": "move the method", "why": "it envies c"},
        {"file": "a/b.py", "change": "update the caller", "why": "the move"},
        {"file": "a/c.py", "change": "receive the method", "why": "it owns the data"},
    ]
    text = json.dumps({"steps": steps, "summary": "move it"})
    done = proposals(ScriptedModel(text)).run(CAUSE, "Split.")
    assert done.outcome == "planned"
    assert done.steps == 3


def test_the_same_change_to_the_same_file_twice_is_still_a_repeat() -> None:
    step = {"file": "a/b.py", "change": "Move the method", "why": "w"}
    again = {"file": "A/B.py", "change": "move the METHOD", "why": "other reason"}
    text = json.dumps({"steps": [step, again], "summary": "s"})
    done = proposals(ScriptedModel(text)).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-reply", "duplicate-step")


def test_a_repeat_spelled_with_a_trailing_dot_is_still_a_repeat() -> None:
    step = {"file": "a/b.py", "change": "move it", "why": "w"}
    again = {"file": "a/b.py.", "change": "move it", "why": "w"}
    text = json.dumps({"steps": [step, again], "summary": "s"})
    done = proposals(ScriptedModel(text)).run(CAUSE, "Split.")
    assert (done.outcome, done.reason) == ("rejected-reply", "duplicate-step")
