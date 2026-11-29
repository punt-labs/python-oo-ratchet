"""The Claude Code plugin ships `/oo-ratchet:improve`.

Layout follows punt-kit standards/plugins.md "Plugin Directory Layout":
plugin content lives in `plugin/`, the manifest in
`plugin/.claude-plugin/plugin.json`, one command file per slash command in
`plugin/commands/`. Every test parses the real files.
"""

from __future__ import annotations

import json
import re
import shlex
import tomllib
from pathlib import Path
from typing import Any

import pytest

from oo_ratchet.gates import GATES

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugin"
MANIFEST = PLUGIN / ".claude-plugin" / "plugin.json"
COMMANDS = PLUGIN / "commands"
IMPROVE = COMMANDS / "improve.md"
PLACEHOLDER_FLAGS = {"-h", "--help"}


def _manifest() -> dict[str, Any]:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _split_command(path: Path) -> tuple[dict[str, str], str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n(.*)", text, re.DOTALL)
    assert match, f"{path} has no YAML frontmatter"
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip().strip('"')
    return fields, match.group(2)


def _tools(fields: dict[str, str]) -> list[str]:
    """Split a comma-separated allowed-tools value, honoring parentheses."""
    tools: list[str] = []
    depth = 0
    current = ""
    for char in fields["allowed-tools"]:
        depth += char == "("
        depth -= char == ")"
        if char == "," and depth == 0:
            tools.append(current.strip())
            current = ""
        else:
            current += char
    if current.strip():
        tools.append(current.strip())
    return tools


def _commands(body: str) -> list[list[str]]:
    found: list[list[str]] = []
    for line in body.splitlines():
        for span in re.findall(r"`([^`]*oo-ratchet[^`]*)`", line):
            words = shlex.split(span)
            if len(words) > 1 and words[0] == "oo-ratchet":
                found.append(words[1:])
    return found


def _known_flags(help_text: str) -> set[str]:
    return set(re.findall(r"(?<![\w-])--?[A-Za-z][\w-]*", help_text))


def test_plugin_manifest_declares_improve_command() -> None:
    manifest = _manifest()
    assert manifest["name"] == "oo-ratchet"
    assert IMPROVE.is_file()


def test_manifest_has_the_required_fields() -> None:
    manifest = _manifest()
    for key in ("name", "description", "version", "author"):
        assert manifest.get(key), key
    assert manifest["author"] == {
        "name": "Punt Labs",
        "email": "hello@punt-labs.com",
    }
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])


def test_manifest_version_is_the_package_version() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    assert _manifest()["version"] == pyproject["project"]["version"]


def test_manifest_declares_no_mcp_server() -> None:
    assert "mcpServers" not in _manifest()


def test_every_command_file_is_the_improve_command() -> None:
    assert [p.name for p in sorted(COMMANDS.iterdir())] == ["improve.md"]


def test_improve_frontmatter_documents_rounds() -> None:
    fields, _ = _split_command(IMPROVE)
    assert fields["description"]
    assert "--rounds N" in fields["argument-hint"]


ARBITRARY_EXECUTORS = {
    "uv", "uvx", "sh", "bash", "zsh", "dash", "python", "python3", "env",
    "xargs", "sudo", "npx", "node", "eval", "exec", "gh", "curl", "ssh",
}  # fmt: skip
GIT_SUBCOMMANDS = {"status", "diff", "log", "add", "commit", "restore", "rev-parse"}
MAKE_TARGETS = {"check", "lint", "test", "type"}
FILE_TOOLS = {"Read", "Edit", "Write", "Glob", "Grep"}


def _bash_words(tool: str) -> list[str]:
    """The command words of `Bash(<prefix>:*)`, or fail if it is not that shape."""
    match = re.fullmatch(r"Bash\((.+):\*\)", tool)
    assert match, f"Bash entry must be a `prefix:*` pattern: {tool}"
    return match.group(1).split()


def _assert_entry_is_allowed(tool: str) -> None:
    if tool in FILE_TOOLS:
        return
    assert tool.startswith("Bash("), f"only Bash(...) and file tools: {tool}"
    words = _bash_words(tool)
    head = words[0]
    assert head not in ARBITRARY_EXECUTORS, f"runs arbitrary commands: {tool}"
    if head == "oo-ratchet":
        assert words == ["oo-ratchet"], tool
    elif head == "git" and words[1:2] == ["restore"]:
        # `git restore -- PATH` restores from the index and discards a round's
        # edits. Any other form (`--source=REV`, `--staged`) can write old
        # content over the goal tables or a baseline, so it is not granted.
        assert words == ["git", "restore", "--"], tool
    elif head == "git":
        assert len(words) == 2 and words[1] in GIT_SUBCOMMANDS, tool
    elif head == "make":
        assert len(words) == 2 and words[1] in MAKE_TARGETS, tool
    else:
        raise AssertionError(f"command not in the allowlist: {tool}")


def test_improve_allowed_tools_are_an_exact_allowlist() -> None:
    fields, _ = _split_command(IMPROVE)
    tools = _tools(fields)
    assert "Bash(oo-ratchet:*)" in tools
    assert "Edit" in tools
    for tool in tools:
        _assert_entry_is_allowed(tool)


def test_improve_allowed_tools_cannot_reach_push_or_remote() -> None:
    fields, _ = _split_command(IMPROVE)
    reachable = {
        " ".join(_bash_words(t)) for t in _tools(fields) if t.startswith("Bash(")
    }
    for banned in ("git push", "git remote", "git config", "git reset", "gh"):
        assert banned not in reachable, banned
    assert not any(t.startswith("mcp__") for t in _tools(fields))


@pytest.mark.parametrize(
    "tool",
    [
        "Bash(uv run:*)",
        "Bash(uvx:*)",
        "Bash(make:*)",
        "Bash(env:*)",
        "Bash(bash:*)",
        "Bash(python3:*)",
        "Bash(git push:*)",
        "Bash(git remote:*)",
        "Bash(git -c:*)",
        "Bash(git restore:*)",
        "Bash(git restore --source:*)",
        "Bash(git restore --staged:*)",
        "Bash(gh pr:*)",
        "Bash",
        "mcp__github__create_pull_request",
    ],
)
def test_allowlist_check_rejects_wrappers_and_push(tool: str) -> None:
    with pytest.raises(AssertionError):
        _assert_entry_is_allowed(tool)


def test_improve_body_runs_the_guide_and_rounds_argument() -> None:
    _, body = _split_command(IMPROVE)
    assert "`oo-ratchet goal guide`" in body
    assert "$ARGUMENTS" in body
    assert "--rounds" in body
    assert "ask" in body.lower()


def test_improve_body_never_asks_for_a_pull_request() -> None:
    _, body = _split_command(IMPROVE)
    lowered = body.lower()
    for banned in ("pull request", "gh pr", "git push", "open a pr"):
        assert banned not in lowered, banned


def test_every_plugin_oo_ratchet_command_is_real(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, body = _split_command(IMPROVE)
    commands = _commands(body)
    assert commands
    for words in commands:
        assert words[0] in GATES, words
        with pytest.raises(SystemExit):
            GATES[words[0]](["--help"])
        known = _known_flags(capsys.readouterr().out)
        for word in words[1:]:
            if word.startswith("-") and word not in PLACEHOLDER_FLAGS:
                assert word in known, f"{words[0]}: unknown flag {word}"


def test_plugin_is_outside_the_wheel_source() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    module = pyproject["tool"]["uv"]["build-backend"]["module-name"]
    assert (ROOT / "src" / module).is_dir()
    assert not (ROOT / "src" / module / "plugin").exists()
    assert not PLUGIN.is_relative_to(ROOT / "src")


def test_plugin_ships_readme_and_license() -> None:
    assert (PLUGIN / "README.md").is_file()
    assert (PLUGIN / "LICENSE").read_text("utf-8") == (ROOT / "LICENSE").read_text(
        "utf-8"
    )
