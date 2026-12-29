"""``enable`` turns the plugin and its permissions on; ``disable`` takes them out."""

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
LISTED = json.dumps([{"id": PLUGIN, "scope": "user", "enabled": True}])
SETTINGS = {
    "local": (".claude/settings.local.json", ".punt-labs/local/oo-ratchet"),
    "project": (".claude/settings.json", ".punt-labs/oo-ratchet"),
}
MINE = """{
  "model": "x",
  "permissions": {
    "allow": [
      "Bash(oo-ratchet:*)"
    ]
  }
}
"""


@pytest.fixture
def root(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a fresh repository, made the working directory."""
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox.root


def _calls(stub: Path) -> list[str]:
    calls = stub / "calls"
    return calls.read_text().splitlines() if calls.exists() else []


@pytest.mark.parametrize("scope", ["local", "project"])
def test_the_rules_and_plugin_go_on_and_off_at_the_scope(
    root: Path, claude_stub: Path, scope: str
) -> None:
    (claude_stub / "list").write_text(LISTED)
    settings, home = SETTINGS[scope]
    (root / ".claude").mkdir()
    (root / settings).write_text(MINE)
    assert main(["enable", "--scope", scope]) == 0
    rules = json.loads((root / settings).read_text())["permissions"]
    assert rules["allow"] == ["Bash(oo-ratchet:*)", "Skill(oo-ratchet:*)"]
    assert "Bash(oo-ratchet enable:*)" in rules["ask"]
    assert (root / home / "granted.json").is_file()
    assert f"{root}|plugin enable {PLUGIN} --scope {scope}" in _calls(claude_stub)
    assert main(["disable", "--scope", scope]) == 0
    assert (root / settings).read_text() == MINE
    assert not (root / home / "granted.json").exists()
    assert f"{root}|plugin disable {PLUGIN} --scope {scope}" in _calls(claude_stub)


@pytest.mark.parametrize("record", [None, "nonsense"])
def test_without_a_record_disable_leaves_the_rules_and_says_so(
    root: Path, record: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["enable", "--scope", "project"]) == 0
    held = root / ".punt-labs/oo-ratchet/granted.json"
    held.unlink()
    if record:
        held.write_text(record)
    before = (root / ".claude/settings.json").read_bytes()
    capsys.readouterr()
    assert main(["disable", "--scope", "project"]) == 0
    assert (root / ".claude/settings.json").read_bytes() == before
    assert "are left as they are" in capsys.readouterr().out


def test_a_settings_file_that_does_not_parse_is_left_untouched(
    root: Path, claude_stub: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (root / ".claude").mkdir()
    (root / ".claude/settings.local.json").write_text("{")
    assert main(["enable"]) == 2
    assert ".claude/settings.local.json is not valid JSON" in capsys.readouterr().err
    assert (root / ".claude/settings.local.json").read_text() == "{"
    assert not (root / "CLAUDE.local.md").exists()
    assert _calls(claude_stub) == []


@pytest.mark.usefixtures("root")
def test_git_does_not_see_the_local_record(git_sandbox: GitSandbox) -> None:
    git_sandbox.write(
        ".gitignore",
        ".punt-labs/local/\nCLAUDE.local.md\n.claude/settings.local.json\n",
    )
    assert main(["enable"]) == 0
    assert git_sandbox.run_git("status", "--porcelain", "-uall") == "?? .gitignore\n"


@pytest.mark.usefixtures("root")
def test_a_plugin_not_installed_is_named_and_not_an_error(
    claude_stub: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["enable"]) == 0
    out = capsys.readouterr().out
    assert f"claude plugin enable {PLUGIN} --scope local" in out
    assert all("plugin enable" not in call for call in _calls(claude_stub))


@pytest.mark.parametrize(
    ("says", "exit_code"),
    [(f'Plugin "{PLUGIN}" is already enabled at local scope', 0), ("boom", 1)],
)
@pytest.mark.usefixtures("root")
def test_a_claude_failure_is_reported(
    claude_stub: Path,
    says: str,
    exit_code: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (claude_stub / "list").write_text(LISTED)
    (claude_stub / "says").write_text(says)
    (claude_stub / "code").write_text("1")
    assert main(["enable", "--json"]) == exit_code
    captured = capsys.readouterr()
    assert json.loads(captured.out)["ok"] is (exit_code == 0)
    assert ("boom" in captured.err) is (exit_code == 1)


def test_a_settings_file_linked_outside_is_refused_though_it_needs_no_rule(
    root: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    assert main(["enable", "--scope", "project"]) == 0
    outside = tmp_path_factory.mktemp("outside") / "settings.json"
    (root / ".claude/settings.json").rename(outside)
    (root / ".claude/settings.json").symlink_to(outside)
    assert main(["enable", "--scope", "project"]) == 2
