"""``status`` and ``doctor`` say whether oo-ratchet is on, at which scope."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

PLUGIN = "oo-ratchet@punt-labs"


@pytest.fixture
def root(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a fresh repository with a package, made the working directory."""
    git_sandbox.write("app/__init__.py", "from __future__ import annotations\n")
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox.root


@pytest.mark.parametrize(
    ("steps", "state", "phrase"),
    [
        ([], (False, None, False), "off (not enabled)"),
        (["enable"], (True, "local", False), "on (local scope)"),
        (["enable --scope project"], (True, "project", False), "on (project scope)"),
        (
            ["enable --scope project", "disable"],
            (False, "project", False),
            "off for this checkout",
        ),
        (["disable --scope project --opt-out"], (False, None, True), "opted out"),
    ],
)
@pytest.mark.parametrize("command", [["status", "app"], ["doctor"]])
def test_the_state_is_reported(
    root: Path,
    command: list[str],
    steps: list[str],
    state: tuple[bool, str | None, bool],
    phrase: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for step in steps:
        assert main(step.split()) == 0
    capsys.readouterr()
    assert main([*command, "--json"]) == 0
    found = json.loads(capsys.readouterr().out)["enablement"]
    assert (found["on"], found["scope"], found["opted_out"]) == state
    assert main(command) == 0
    assert phrase in capsys.readouterr().out
    assert not list(root.glob(".punt-labs/oo-ratchet/*-baseline.json"))


@pytest.mark.parametrize(
    ("listed", "phrase"),
    [
        ([], "not installed"),
        ([{"id": PLUGIN, "enabled": False}], "claude plugin enable"),
        ([{"id": PLUGIN, "enabled": True}], "on in this repository"),
    ],
)
@pytest.mark.usefixtures("root")
def test_doctor_reports_the_plugin(
    listed: list[dict[str, object]],
    phrase: str,
    claude_stub: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (claude_stub / "list").write_text(json.dumps(listed))
    assert main(["doctor", "--json"]) == 0
    checks = json.loads(capsys.readouterr().out)["checks"]
    assert phrase in next(c["detail"] for c in checks if c["name"] == "plugin")
