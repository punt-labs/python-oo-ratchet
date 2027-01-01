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
import textwrap
import tomllib
from pathlib import Path
from typing import Any, cast

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.core.adapters.edgecli import EdgeCli
from oo_ratchet.gates import GATES

ROOT = Path(__file__).resolve().parent.parent.parent
PLUGIN = ROOT / "plugin"
MANIFEST = PLUGIN / ".claude-plugin" / "plugin.json"
COMMANDS = PLUGIN / "commands"
IMPROVE = COMMANDS / "improve.md"
PLACEHOLDER_FLAGS = {"-h", "--help"}

# Every slash command the plugin ships; each has a `-dev` twin in the dev tree.
SOURCE_NAMES = (
    "advise",
    "check",
    "goal",
    "improve",
    "setup",
    "status",
    "summary",
    "update",
)
"""The commands that run over a package's source."""

NAMES = (*SOURCE_NAMES, "disable", "enable")

GIT_READ = ("Bash(git rev-parse:*)", "Bash(git status:*)", "Bash(git diff:*)")
GATES_CHECKED = ("oo", "coupling", "suppressions", "layers")

# The exact `allowed-tools` of each command. A command may run only the
# oo-ratchet verbs it needs, and only `update`, `setup` and `improve` may write a
# baseline.
EXPECTED_TOOLS: dict[str, tuple[str, ...]] = {
    "disable": ("Bash(oo-ratchet disable:*)", "Read"),
    "enable": ("Bash(oo-ratchet enable:*)", "Read"),
    "advise": (
        "Bash(oo-ratchet goal propose:*)",
        "Bash(git rev-parse:*)",
        "Read",
        "Glob",
        "Grep",
    ),
    "check": (
        *(f"Bash(oo-ratchet {gate} check:*)" for gate in GATES_CHECKED),
        "Bash(oo-ratchet design check:*)",
        "Bash(oo-ratchet goal show:*)",
        "Bash(git merge-base:*)",
        "Bash(git rev-parse:*)",
        "Read",
        "Glob",
    ),
    "goal": (
        "Bash(oo-ratchet goal show:*)",
        "Bash(git rev-parse:*)",
        "Bash(git diff:*)",
        "Read",
        "Edit",
        "Glob",
        "Grep",
    ),
    "improve": (
        "Bash(oo-ratchet goal:*)",
        *(f"Bash(oo-ratchet {gate} update:*)" for gate in GATES_CHECKED),
        "Bash(git rev-parse:*)",
        "Bash(git status:*)",
        "Bash(git diff:*)",
        "Bash(git log:*)",
        "Bash(git add:*)",
        "Bash(git commit:*)",
        "Bash(git restore --:*)",
        "Bash(make check)",
        "Bash(make lint)",
        "Bash(make test)",
        "Bash(make type)",
        "Read",
        "Edit",
        "Write",
        "Glob",
        "Grep",
    ),
    "setup": (
        "Bash(oo-ratchet layers suggest:*)",
        *(f"Bash(oo-ratchet {gate} update:*)" for gate in GATES_CHECKED),
        "Bash(oo-ratchet goal show:*)",
        "Bash(oo-ratchet enable:*)",
        *GIT_READ[:2],
        "Read",
        "Edit",
        "Write",
        "Glob",
        "Grep",
    ),
    "status": ("Bash(oo-ratchet goal show:*)", "Read", "Glob", "Grep"),
    "summary": (
        "Bash(oo-ratchet goal summary:*)",
        "Bash(git rev-parse:*)",
        "Bash(git log:*)",
        "Read",
    ),
    "update": (
        *(f"Bash(oo-ratchet {gate} update:*)" for gate in GATES_CHECKED),
        "Bash(git merge-base:*)",
        *GIT_READ,
        "Read",
    ),
}
WRITERS = {"improve", "setup", "update"}


def _manifest() -> dict[str, Any]:
    data: Any = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return cast("dict[str, Any]", data)


FRONTMATTER_LINE = re.compile(r"[A-Za-z][A-Za-z-]*: \S.*")


def _parse_command(text: str) -> tuple[dict[str, str], str]:
    """Parse a command file, accepting only single-line `key: value` scalars.

    A continuation line, a duplicate key or a flow/block value would let YAML
    read more into a field than this parser sees, so each one is an error.
    """
    match = re.match(r"---\n(.*?)\n---\n(.*)", text, re.DOTALL)
    assert match, "no YAML frontmatter"
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        assert FRONTMATTER_LINE.fullmatch(line), f"not a `key: value` line: {line!r}"
        key, _, value = line.partition(": ")
        assert key not in fields, f"duplicate key {key}"
        value = value.strip()
        assert value[0] not in "[{|>&*!", f"non-scalar value for {key}: {value}"
        fields[key] = value.strip('"')
    return fields, match.group(2)


def _split_command(path: Path) -> tuple[dict[str, str], str]:
    return _parse_command(path.read_text(encoding="utf-8"))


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


#: The working tree is the dev state: the plugin is `oo-ratchet-dev` and every
#: command has a `-dev` twin. The tagged release commit is the swapped state: the
#: plugin is `oo-ratchet` and no `-dev` file remains (`scripts/release-plugin.sh`).
#: Both are valid; a mixture of the two is not.
IS_DEV = _manifest()["name"].endswith("-dev")
DEV_ONLY = pytest.mark.skipif(
    not IS_DEV, reason="the tagged release commit carries no -dev twins"
)
#: File-name suffixes of a command and its twin, for tests that read both.
SUFFIXES = ("", pytest.param("-dev", marks=DEV_ONLY))


def test_plugin_manifest_declares_improve_command() -> None:
    manifest = _manifest()
    assert manifest["name"] == ("oo-ratchet-dev" if IS_DEV else "oo-ratchet")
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


def test_manifest_description_holds_under_either_plugin_name() -> None:
    """The release swap renames the plugin and leaves the description alone.

    A slash command carries the plugin's name, so one written there is wrong in
    one of the two states.
    """
    assert "/oo-ratchet" not in _manifest()["description"]


def test_manifest_version_is_the_package_version() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    assert _manifest()["version"] == pyproject["project"]["version"]


def test_manifest_declares_no_mcp_server() -> None:
    assert "mcpServers" not in _manifest()


def test_every_command_file_is_a_command_or_its_dev_twin() -> None:
    expected = [f"{n}.md" for n in NAMES]
    if IS_DEV:
        expected += [f"{n}-dev.md" for n in NAMES]
    assert [p.name for p in sorted(COMMANDS.iterdir())] == sorted(expected)


def _to_dev(body: str) -> str:
    """A production body as its twin writes it: follow-ups name the dev commands."""
    return re.sub(r"/oo-ratchet:([a-z]+)", r"/oo-ratchet-dev:\1-dev", body)


@DEV_ONLY
@pytest.mark.parametrize("name", NAMES)
def test_the_dev_twin_is_the_command_marked_as_dev(name: str) -> None:
    """The working tree is the dev namespace; the twin runs the installed binary.

    The release script removes every `*-dev.md` from the tagged commit, so the
    marketplace plugin carries only the production commands. The twin may use the
    binary name only because the dev install is editable (punt-kit plugins.md),
    so its body is the production body, with every follow-up command renamed into
    the dev namespace, plus the rule that checks the install.
    """
    dev_fields, dev_body = _split_command(COMMANDS / f"{name}-dev.md")
    fields, body = _split_command(COMMANDS / f"{name}.md")
    expected = _to_dev(body)
    assert dev_body.startswith(expected)
    assert "/oo-ratchet:" not in dev_body
    rule = " ".join(dev_body[len(expected) :].split())
    assert "run `oo-ratchet doctor`" in rule
    assert "read its `install` line" in rule
    assert "editable install of" in rule
    assert "the oo-ratchet checkout that supplies this plugin" in rule
    assert "not necessarily the checkout that holds `SRC`" in rule
    assert "uv tool install --editable ." in rule
    assert "a release prints the same guide" in rule
    assert dev_fields["description"] == f"[dev] {fields['description']}"
    assert {k: v for k, v in dev_fields.items() if k != "description"} == {
        k: v for k, v in fields.items() if k != "description"
    }


@pytest.mark.parametrize("name", NAMES)
def test_every_command_has_a_description_and_an_argument_hint(name: str) -> None:
    fields, _ = _split_command(COMMANDS / f"{name}.md")
    assert fields["description"]
    assert fields["argument-hint"]


def test_improve_frontmatter_documents_rounds() -> None:
    fields, _ = _split_command(IMPROVE)
    assert fields["description"]
    assert "--rounds N" in fields["argument-hint"]


ARBITRARY_EXECUTORS = {
    "uv", "uvx", "sh", "bash", "zsh", "dash", "python", "python3", "env",
    "xargs", "sudo", "npx", "node", "eval", "exec", "gh", "curl", "ssh",
}  # fmt: skip
GIT_SUBCOMMANDS = {
    "status", "diff", "log", "add", "commit", "restore", "rev-parse", "merge-base",
}  # fmt: skip
MAKE_TARGETS = {"check", "lint", "test", "type"}
GOAL_VERBS = {"show", "summary", "propose", "guide"}
FILE_TOOLS = {"Read", "Edit", "Write", "Glob", "Grep"}


def _bash_entry(tool: str) -> tuple[list[str], bool]:
    """The command words of a `Bash(...)` entry and whether it is an exact match.

    `Bash(make check)` matches that command only; `Bash(git log:*)` matches the
    prefix followed by any arguments.
    """
    match = re.fullmatch(r"Bash\((.+)\)", tool)
    assert match, f"only Bash(...) and file tools: {tool}"
    inner = match.group(1)
    prefix = inner.endswith(":*")
    return (inner[:-2] if prefix else inner).split(), not prefix


def _bash_words(tool: str) -> list[str]:
    return _bash_entry(tool)[0]


def _bash_verb(tool: str) -> str | None:
    """The verb an `oo-ratchet <noun> <verb>` entry grants, else None."""
    if not tool.startswith("Bash(oo-ratchet "):
        return None
    words = _bash_words(tool)
    return words[2] if len(words) > 2 else None


def _oo_ratchet_entry_is_allowed(words: list[str]) -> bool:
    """Whether a prefix of an `oo-ratchet` command may be pre-approved.

    The goal verbs, a gate's `check` or `update`, `layers suggest`,
    `design check`, `enable` and `disable` are. `rebaseline` and `relax` loosen a
    baseline, so they are never granted, and neither is a bare noun, a prefix of
    every verb.
    """
    if words in (["oo-ratchet", "enable"], ["oo-ratchet", "disable"]):
        return True
    if words[:2] == ["oo-ratchet", "goal"]:
        return len(words) == 2 or (len(words) == 3 and words[2] in GOAL_VERBS)
    if len(words) != 3 or words[1] not in {*GATES_CHECKED, "design"}:
        return False
    if words[1] == "design":
        return words[2] == "check"
    allowed: set[str] = {"check", "update"}
    if words[1] == "layers":
        allowed.add("suggest")
    return words[2] in allowed


def _assert_entry_is_allowed(tool: str) -> None:
    if tool in FILE_TOOLS:
        return
    words, exact = _bash_entry(tool)
    assert words, tool
    head = words[0]
    assert head not in ARBITRARY_EXECUTORS, f"runs arbitrary commands: {tool}"
    if head == "oo-ratchet":
        assert not exact and _oo_ratchet_entry_is_allowed(words), tool
    elif head == "git" and words[1:2] == ["restore"]:
        # `git restore -- PATH` restores from the index and discards a round's
        # edits. Any other form (`--source=REV`, `--staged`) can write old
        # content over the goal tables or a baseline, so it is not granted.
        assert words == ["git", "restore", "--"] and not exact, tool
    elif head == "git":
        assert len(words) == 2 and words[1] in GIT_SUBCOMMANDS and not exact, tool
    elif head == "make":
        # Exact: trailing arguments (`LINTER=...`, `--eval=...`) run commands.
        assert len(words) == 2 and words[1] in MAKE_TARGETS and exact, tool
    else:
        raise AssertionError(f"command not in the allowlist: {tool}")


@pytest.mark.parametrize("name", NAMES)
def test_allowed_tools_are_the_exact_allowlist_of_each_command(name: str) -> None:
    fields, _ = _split_command(COMMANDS / f"{name}.md")
    tools = _tools(fields)
    assert tools == list(EXPECTED_TOOLS[name])
    for tool in tools:
        _assert_entry_is_allowed(tool)


@pytest.mark.parametrize("name", NAMES)
def test_allowed_tools_cannot_reach_push_or_remote(name: str) -> None:
    fields, _ = _split_command(COMMANDS / f"{name}.md")
    reachable = {
        " ".join(_bash_words(t)) for t in _tools(fields) if t.startswith("Bash(")
    }
    for banned in ("git push", "git remote", "git config", "git reset", "gh"):
        assert banned not in reachable, banned
    assert not any(t.startswith("mcp__") for t in _tools(fields))


@pytest.mark.parametrize("name", NAMES)
def test_only_the_writing_commands_may_write_a_baseline(name: str) -> None:
    fields, _ = _split_command(COMMANDS / f"{name}.md")
    writes = [t for t in _tools(fields) if _bash_verb(t) == "update"]
    assert bool(writes) == (name in WRITERS), name


@pytest.mark.parametrize("name", NAMES)
def test_no_command_pre_approves_or_asks_for_a_loosening_verb(name: str) -> None:
    fields, body = _split_command(COMMANDS / f"{name}.md")
    text = " ".join(_tools(fields)) + " " + body
    found = re.findall(r"oo-ratchet\s+\S+\s+(relax|rebaseline)\b", text)
    assert not found, found


@pytest.mark.parametrize(
    "tool",
    [
        "Bash(uv run:*)",
        "Bash(uvx:*)",
        "Bash(make:*)",
        "Bash(make check:*)",
        "Bash(make lint LINTER=x)",
        "Bash(oo-ratchet:*)",
        "Bash(oo-ratchet oo:*)",
        "Bash(oo-ratchet goal)",
        "Bash(oo-ratchet oo rebaseline:*)",
        "Bash(oo-ratchet oo relax:*)",
        "Bash(oo-ratchet coupling rebaseline:*)",
        "Bash(oo-ratchet suppressions rebaseline:*)",
        "Bash(oo-ratchet suppressions relax:*)",
        "Bash(oo-ratchet layers --allow-config-change:*)",
        "Bash(oo-ratchet oo suggest:*)",
        "Bash(oo-ratchet oo check)",
        "Bash(oo-ratchet oo --update:*)",
        "Bash(oo-ratchet design:*)",
        "Bash(oo-ratchet design diff:*)",
        "Bash(oo-ratchet design --base-ref:*)",
        "Bash(oo-ratchet goal show --json)",
        "Bash(oo-ratchet goal unknown:*)",
        "Bash(git merge-base)",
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


def _verb_help(words: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    """Return the help of ``oo-ratchet NOUN VERB``, failing on an unknown verb."""
    capsys.readouterr()
    code = main([*words[:2], "-h"])
    captured = capsys.readouterr()
    assert code == 0, f"unknown verb in {words}: {captured.err}"
    return captured.out


def _assert_flags_are_known(words: list[str], flags: list[str], help_text: str) -> None:
    known = _known_flags(help_text)
    for word in flags:
        if word.startswith("-") and word not in PLACEHOLDER_FLAGS:
            assert word in known, f"{' '.join(words)}: unknown flag {word}"


def _assert_commands_are_real(body: str, capsys: pytest.CaptureFixture[str]) -> None:
    commands = _commands(body)
    assert commands
    for words in commands:
        if words[0] in ("enable", "disable"):
            # A command without a verb: its flags follow it directly.
            capsys.readouterr()
            assert main([words[0], "-h"]) == 0
            _assert_flags_are_known(words[:1], words[1:], capsys.readouterr().out)
            continue
        assert words[0] in GATES, words
        assert len(words) > 1, f"no verb in {words}"
        known = _known_flags(_verb_help(words, capsys))
        for word in words[2:]:
            if word.startswith("-") and word not in PLACEHOLDER_FLAGS:
                assert word in known, f"{words[0]} {words[1]}: unknown flag {word}"


@pytest.mark.parametrize("name", NAMES)
def test_every_plugin_oo_ratchet_command_is_real(
    name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _, body = _split_command(COMMANDS / f"{name}.md")
    _assert_commands_are_real(body, capsys)


REQUIRED_TEXT: dict[str, tuple[str, ...]] = {
    "disable": (
        "`oo-ratchet disable`",
        "--opt-out",
        "bare word `project` or `local`",
        "Exit 1 means",
    ),
    "enable": (
        "`oo-ratchet enable`",
        "--clear-opt-out",
        "--refresh",
        "bare word `project` or `local`",
        "Exit 1 means",
    ),
    "advise": (
        "`oo-ratchet goal propose",
        "--dry-run-prompt",
        "Predicted impact on the score",
        "Change no file",
    ),
    "check": (
        "git merge-base origin/BASE HEAD",
        "`oo-ratchet oo check --base-ref",
        "`oo-ratchet coupling check --base-ref",
        "`oo-ratchet suppressions check --base-ref",
        "`oo-ratchet layers check --base-ref",
        "`oo-ratchet design check --base-ref",
        "--require-base",
    ),
    "goal": (
        "`oo-ratchet goal show",
        "[tool.oo-ratchet.goal.",
        "Never raise",
    ),
    "improve": ("`oo-ratchet goal guide`", "--rounds"),
    "setup": (
        "`oo-ratchet layers suggest",
        "`oo-ratchet suppressions update",
        "`oo-ratchet oo update",
        "`oo-ratchet coupling update",
        "`oo-ratchet layers update",
        "`oo-ratchet goal show",
        "`oo-ratchet enable --scope project`",
        ".punt-labs/oo-ratchet/",
    ),
    "status": ("`oo-ratchet goal show", "--all", "--next"),
    "summary": (
        "`oo-ratchet goal summary",
        "--since",
    ),
    "update": (
        "`oo-ratchet suppressions update",
        "`oo-ratchet oo update",
        "`oo-ratchet coupling update",
        "`oo-ratchet layers update",
        ".punt-labs/oo-ratchet/",
    ),
}


@pytest.mark.parametrize("name", NAMES)
def test_each_command_body_says_what_it_does(name: str) -> None:
    _, body = _split_command(COMMANDS / f"{name}.md")
    for text in REQUIRED_TEXT[name]:
        assert text in body, f"{name}: {text!r}"


def _text(name: str) -> str:
    """A production command's body with its line wrapping flattened."""
    _, body = _split_command(COMMANDS / f"{name}.md")
    return " ".join(body.split())


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_check_says_a_first_run_moves_a_legacy_state_file(suffix: str) -> None:
    text = _text(f"check{suffix}")
    assert "state files in its root" in text
    assert "gets them moved into `.punt-labs/oo-ratchet/`" in text


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_goal_refuses_an_allowance_the_cli_would_reject(suffix: str) -> None:
    assert "`N` is a whole number, 0 or more" in _text(f"goal{suffix}")


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_setup_adds_the_goal_tables_a_repository_lacks(suffix: str) -> None:
    text = _text(f"setup{suffix}")
    assert "add each goal table that is missing" in text
    assert "Set `allow` only on the tables this run added" in text
    assert "for each goal table this run added for an earlier package" in text
    assert "for each goal table already there raise" not in text
    assert "Leave the goal tables that were there before this run unchanged" in text


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_summary_deepens_a_shallow_clone(suffix: str) -> None:
    text = _text(f"summary{suffix}")
    assert "git rev-parse --is-shallow-repository" in text
    spec = "+refs/heads/main:refs/remotes/origin/main"
    assert f"`git fetch origin {spec}`" in text
    assert f"`git fetch --unshallow origin {spec}`" in text


@pytest.mark.parametrize("name", ["check", "update"])
@pytest.mark.parametrize("suffix", SUFFIXES)
def test_a_shallow_clone_is_deepened_before_the_merge_base(
    name: str, suffix: str
) -> None:
    text = _text(f"{name}{suffix}")
    assert "git rev-parse --is-shallow-repository" in text
    assert "`git fetch --unshallow origin +refs/heads/BASE:" in text
    assert text.index("--unshallow") < text.index("if it still fails")


def test_setup_never_gives_an_unclassified_module_a_ring() -> None:
    text = _text("setup")
    assert "joins `domain`" not in text
    assert "stays unassigned" in text
    assert "an IO-free module can belong to any ring" in text


def test_setup_does_not_call_unresolved_layers_a_met_goal() -> None:
    text = _text("setup")
    assert "gap to resolve, not an allowance" in text
    assert "setup is not complete" in text
    assert "confirm that every check is met" not in text


def test_setup_installs_the_agent_guide_for_the_whole_repository() -> None:
    """A repository that is set up tells every agent working in it to run the gates."""
    text = _text("setup")
    assert "`oo-ratchet enable --scope project`" in text
    assert ".punt-labs/oo-ratchet/CLAUDE.md" in text
    assert "`No such command 'enable'`" in text
    assert "say the guide is not fully installed" in text
    assert "permission rules" in text
    assert "Exit 1 means" in text
    assert "`.claude/settings.json`" in text


def test_setup_covers_a_repository_with_several_packages() -> None:
    """docs/CONFIGURING.md, "A Repository with Several Packages"."""
    text = _text("setup")
    assert "One import name in several directories" in text
    assert "run every step once with `SRC` left out" in text
    assert "Do steps 1 to 3 once for each package" in text
    assert "for the main package only" in text
    assert "Do step 4 once" in text
    assert "count any one package has" in text


def test_setup_says_the_gates_do_not_run_in_ci_yet() -> None:
    text = _text("setup")
    assert "Nothing runs the gates in CI yet" in text
    assert "If a workflow already runs the gates, say which" in text
    assert "A `Makefile` target that no workflow calls does not count" in text
    assert "docs/CONFIGURING.md#makefile-targets" in text
    assert "docs/CONFIGURING.md#ci-workflow" in text


def test_check_waives_the_must_improve_rule_only_where_ci_does() -> None:
    text = _text("check")
    assert "git rev-parse --abbrev-ref HEAD" in text
    assert "`release/*` or `post-release/*`" in text
    assert "add `--allow-no-improvement` to the `oo` gate" in text
    assert "on any other branch run it without the flag" in text
    assert "If it prints `HEAD`, the checkout is detached" in text
    assert "ask the person which branch" not in text
    assert "without the flag, the stricter reading" in " ".join(text.split())


def test_check_runs_layers_with_or_without_a_table() -> None:
    """CI runs `layers` unconditionally, and without a table it exits 1."""
    text = _text("check")
    assert "Skip `layers`" not in text
    assert "Run all five" in text
    assert "`FAIL: no [tool.oo-ratchet.layers] table above SRC`" in text
    assert "report that as a failure" in text
    assert "`layers` exits 1 for an invalid layer table" in text


def test_check_calls_a_gate_unchecked_only_when_the_gate_says_so() -> None:
    """A baseline missing at the base commit does not always bootstrap."""
    text = _text("check")
    assert "A gate whose baseline does not exist yet passes" not in text
    assert "only when its output says `first-adoption bootstrap pass`" in text
    assert "neither `SHA` nor the tip of `origin/main`" in text
    assert f"`{EdgeCli.MESSAGES['base-predates-baseline']}`" in text
    assert "`suppressions` counts the source at `SHA`" in text
    assert "`layers` still judges the tree" in text


@pytest.mark.parametrize("name", NAMES)
def test_the_readme_lists_each_command_with_its_arguments(name: str) -> None:
    """The plugin README's table shows the arguments the command itself takes."""
    fields, _ = _split_command(COMMANDS / f"{name}.md")
    hint = fields["argument-hint"].strip('"')
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8").replace("\\|", "|")
    assert f"`/oo-ratchet:{name} {hint}`" in readme


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_check_runs_the_goal_after_the_gates_as_ci_does(suffix: str) -> None:
    """CI runs `goal show` too, so five passing gates do not mean CI passes."""
    _, body = _split_command(COMMANDS / f"check{suffix}.md")
    flat = " ".join(body.split())
    goal = "Run `oo-ratchet goal show --base-ref SHA SRC`"
    assert goal in flat
    assert flat.index("`oo-ratchet design check --base-ref") < flat.index(goal)
    assert "Exit 0 means the goal is met or only `advise` targets are over" in flat
    assert "an `enforce` target is over its allowance: report a failed check" in flat
    assert "Exit 2 means no answer: quote the message" in flat


@pytest.mark.parametrize("name", ["setup", "goal", "update"])
def test_the_tables_are_read_and_written_where_the_cli_reads_them(name: str) -> None:
    """The CLI reads the pyproject nearest above `SRC`, not the repository root's."""
    text = _text(name)
    assert "`PYPROJECT` is the file the CLI reads" in text
    assert "the nearest `pyproject.toml` in `SRC` or a directory above it" in text
    assert text.count("`PYPROJECT`") > 1, "the definition is never used"
    for root_only in (
        "into `pyproject.toml`",
        "table to `pyproject.toml`",
        "If `pyproject.toml` already",
        "if `pyproject.toml` has no",
        "tables from `pyproject.toml`",
        "table in `pyproject.toml`",
        "`git diff pyproject.toml`",
    ):
        assert root_only.lower() not in text.lower(), root_only


@pytest.mark.parametrize("name", SOURCE_NAMES)
def test_configured_roots_are_used_by_leaving_the_source_out(name: str) -> None:
    """One `SRC` on the command line makes the CLI ignore `roots`."""
    text = _text(name)
    assert "the roots and namespace under" not in text
    assert (
        "declares both `roots` and `namespace`, leave `SRC` out of every "
        "`oo-ratchet` command" in text
    )
    assert "With `roots` and no `namespace`" in text
    assert "`multiple roots need --namespace or configured namespace`" in text
    assert "Naming one root as `SRC` ignores `roots`" in text


@pytest.mark.parametrize("name", ["setup", "goal", "update"])
def test_the_pyproject_follows_how_the_source_is_passed(name: str) -> None:
    text = _text(name)
    assert "With `SRC` left out because of `roots`, it is the file declaring" in text
    assert "up to the root of the checkout that holds `SRC`" in text
    assert (
        "A git submodule does not end that search: it goes on into the project "
        "that contains it" in text
    )
    assert "(with `roots` under" not in text


def test_setup_creates_a_missing_pyproject_inside_the_checkout() -> None:
    """The lookup stops at a nested checkout's root; a file outside is not read."""
    text = _text("setup")
    assert "create it at the repository root" not in text
    assert "create it at the root of the checkout that holds `SRC`" in text
    assert "If that whole search finds none" in text
    assert "inside a submodule, that is the submodule's own root" in text
    assert "a linked worktree, or a nested repository that is not a submodule" in text


#: The one rule for where a command's `oo-ratchet` and `git` calls run. State
#: and the comparison base follow the current directory, so every command that
#: runs a gate or a goal verb says the same thing.
WORKING_DIRECTORY = (
    "**Working directory.** Pick it once and run every `oo-ratchet` and `git` "
    "command below from it. With `SRC` left out because of `roots`, it is the "
    "directory of the `pyproject.toml` that declares them. Otherwise it is the "
    "root of the checkout that holds `SRC`, the nearest directory at or above "
    "`SRC` with a `.git` entry, and `SRC` is written relative to it. If the shell "
    "is elsewhere, run `cd DIRECTORY` as a command of its own, never joined to "
    "another with `&&`, so that each later command still matches its pre-approval."
)


@pytest.mark.parametrize("name", SOURCE_NAMES)
def test_every_command_carries_the_one_working_directory_rule(name: str) -> None:
    assert _commands(_split_command(COMMANDS / f"{name}.md")[1])
    assert _text(name).count(WORKING_DIRECTORY) == 1


@pytest.mark.parametrize("name", NAMES)
def test_no_command_contradicts_the_working_directory_rule(name: str) -> None:
    rest = _text(name).replace(WORKING_DIRECTORY, "")
    for other in (
        "from the repository root",
        "from that file's directory",
        "Work from",
        "run every command from there",
    ):
        assert other not in rest, other


def test_improve_resolves_the_source_directory_the_guide_names() -> None:
    fields, body = _split_command(IMPROVE)
    assert "[SRC]" in fields["argument-hint"]
    flat = " ".join(body.split())
    assert "replaces `SOURCE_DIR` everywhere in the guide" in flat
    assert "If neither names one, look for `src/*/__init__.py`" in flat


@pytest.mark.parametrize("name", ["setup", "update"])
def test_baselines_are_adopted_in_the_documented_order(name: str) -> None:
    """suppressions, oo, coupling, then layers (docs/CONFIGURING.md)."""
    _, body = _split_command(COMMANDS / f"{name}.md")
    order = [
        body.index(f"`oo-ratchet {gate} update")
        for gate in ("suppressions", "oo", "coupling", "layers")
    ]
    assert order == sorted(order)


@pytest.mark.parametrize("name", NAMES)
def test_a_command_never_asks_for_a_push_or_a_pull_request(name: str) -> None:
    _, body = _split_command(COMMANDS / f"{name}.md")
    lowered = body.lower()
    for banned in ("pull request", "gh pr", "git push", "open a pr"):
        assert banned not in lowered, banned


def _assert_primary_instruction(body: str) -> None:
    assert re.search(r"(?m)^Run `oo-ratchet goal guide` and read its output", body), (
        "the primary instruction is missing"
    )


def test_improve_body_has_the_primary_instruction() -> None:
    _, body = _split_command(IMPROVE)
    _assert_primary_instruction(body)


def test_command_check_rejects_a_misspelled_verb(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, body = _split_command(IMPROVE)
    with pytest.raises(AssertionError, match="unknown verb"):
        _assert_commands_are_real(body.replace("goal guide", "goal guid"), capsys)


def test_command_check_rejects_a_flag_the_verb_lacks(
    capsys: pytest.CaptureFixture[str],
) -> None:
    body = "Run `oo-ratchet goal guide --since x`.\n"
    with pytest.raises(AssertionError, match="unknown flag"):
        _assert_commands_are_real(body, capsys)


def test_command_check_rejects_a_flag_enable_lacks(
    capsys: pytest.CaptureFixture[str],
) -> None:
    body = "Run `oo-ratchet enable --everywhere`.\n"
    with pytest.raises(AssertionError, match="unknown flag"):
        _assert_commands_are_real(body, capsys)


def test_primary_check_rejects_a_body_with_only_the_failure_sentence() -> None:
    _, body = _split_command(IMPROVE)
    start = body.index("Run `oo-ratchet goal guide` and read")
    end = body.index("\n\n", start)
    with pytest.raises(AssertionError, match="primary instruction"):
        _assert_primary_instruction(body[:start] + body[end + 2 :])
    with pytest.raises(AssertionError, match="primary instruction"):
        _assert_primary_instruction(body.replace("goal guide", "goal guid", 1))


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


IMPROVE_TEXT = IMPROVE.read_text(encoding="utf-8")
GOOD_FRONTMATTER = IMPROVE_TEXT.split("\n---\n", 1)[0].splitlines()


def _with_frontmatter(lines: list[str]) -> str:
    return "\n".join([*lines, "---", "body", ""])


@pytest.mark.parametrize(
    "lines",
    [
        [*GOOD_FRONTMATTER, "  Bash(git push:*), Bash(gh:*)"],
        [*GOOD_FRONTMATTER, "allowed-tools: Read"],
        [*GOOD_FRONTMATTER[:-1], "allowed-tools: [Read, Bash(git push:*)]"],
        [*GOOD_FRONTMATTER[:-1], "allowed-tools: >"],
        [*GOOD_FRONTMATTER, "key:value"],
    ],
    ids=["continuation", "duplicate-key", "flow-list", "block-scalar", "no-space"],
)
def test_frontmatter_parser_rejects_ambiguous_yaml(lines: list[str]) -> None:
    with pytest.raises(AssertionError):
        _parse_command(_with_frontmatter(lines))


def test_frontmatter_parser_accepts_the_real_file() -> None:
    fields, _ = _parse_command(IMPROVE_TEXT)
    assert set(fields) == {"description", "argument-hint", "allowed-tools"}


def test_improve_stages_by_explicit_path_only() -> None:
    _, body = _split_command(IMPROVE)
    assert "`git add PATH`" in body
    assert "`rm PATH`" in body
    for banned in ("git add .", "git add -A", "git add --all", "git add -u"):
        assert banned not in body, banned


def test_improve_defaults_to_one_round_without_asking() -> None:
    _, body = _split_command(IMPROVE)
    flat = " ".join(body.split())
    assert "If `--rounds` is missing" in flat
    assert "use 1" in flat
    assert "ask the person how many rounds" not in flat


def test_improve_tells_an_old_cli_to_upgrade() -> None:
    _, body = _split_command(IMPROVE)
    assert "`goal` is not a known command" in body
    assert "`uv tool upgrade punt-oo-ratchet`" in body
    readme = " ".join((PLUGIN / "README.md").read_text(encoding="utf-8").split())
    assert "at a release with the noun-verb commands (`oo-ratchet oo check`)" in readme


@pytest.mark.parametrize("doc", ["CLAUDE.md", "docs/WORKFLOW.md"])
def test_release_docs_name_the_plugin_manifest(doc: str) -> None:
    text = (ROOT / doc).read_text(encoding="utf-8")
    assert "plugin/.claude-plugin/plugin.json" in text


@pytest.mark.parametrize("doc", ["CLAUDE.md", "docs/WORKFLOW.md"])
def test_release_docs_name_every_version_file_and_the_release_command(
    doc: str,
) -> None:
    """`punt release` bumps these five files and is the only way to release."""
    text = " ".join((ROOT / doc).read_text(encoding="utf-8").split())
    for home in ("pyproject.toml", "src/oo_ratchet/__init__.py", "install.sh"):
        assert f"`{home}`" in text, home
    assert "`uv.lock`" in text
    assert "through `punt release`" in text
    assert "never by hand" in text


GUIDE = ROOT / "src" / "oo_ratchet" / "goal" / "improve.md"


CLEAN_TREE_SECTION = (
    "CLEAN TREE "
    "Before anything else, run: git status --porcelain --untracked-files=no "
    "If it prints anything (an edit to a tracked file, staged or not), stop. "
    "Change no file. "
    "Tell the person to use a clean worktree or to set their own changes aside, "
    "then to run you again. "
    "A round discards and commits whole files, "
    "so it must not start on someone's edits."
)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _section_bounds(lines: list[str]) -> tuple[int, int]:
    assert "CLEAN TREE" in lines, "no CLEAN TREE heading"
    start = lines.index("CLEAN TREE")
    end = next(
        i
        for i in range(start + 1, len(lines))
        if re.fullmatch(r"[A-Z][A-Z ]+", lines[i])
    )
    return start, end


def _clean_tree_section(guide: str) -> str:
    start, end = _section_bounds(guide.splitlines())
    return _flat(" ".join(guide.splitlines()[start:end]))


def _assert_clean_tree_placement(guide: str) -> None:
    lines = guide.splitlines()
    start, _ = _section_bounds(lines)
    assert "START" in lines and start < lines.index("START"), "CLEAN TREE after START"
    assert "EACH ROUND" in lines and start < lines.index("EACH ROUND")


def _assert_clean_tree_text(section: str) -> None:
    """The whole section, whitespace-normalized, is exactly the expected rule."""
    assert _flat(section) == CLEAN_TREE_SECTION, f"rule text differs: {section!r}"


def _assert_clean_tree_rule(guide: str) -> None:
    _assert_clean_tree_placement(guide)
    _assert_clean_tree_text(_clean_tree_section(guide))


def test_each_round_records_the_new_scores_before_the_checks() -> None:
    """`oo check` fails a touched file whose stored scores are out of date."""
    each_round = _flat(_round(GUIDE.read_text(encoding="utf-8")))
    checks = each_round.index("run the repository's own checks")
    for command in (
        "oo-ratchet oo update --base-ref START SOURCE_DIR",
        "oo-ratchet coupling update --base-ref START SOURCE_DIR",
        "oo-ratchet suppressions update --base-ref START SOURCE_DIR",
        "oo-ratchet layers update SOURCE_DIR",
    ):
        assert 0 <= each_round.find(command) < checks, command
    assert "does not start one" in each_round
    for legacy in (
        ".oo-baseline.json",
        ".oo-coupling-baseline.json",
        ".suppression-baseline.json",
        ".oo-layers-baseline.json",
    ):
        assert legacy in each_round, legacy
    assert "commit stages both paths, the old one's removal and the new" in each_round
    assert "revert restores the old one and deletes the new" in each_round


def test_each_round_checks_design_against_the_session_start() -> None:
    """CI compares the whole branch, so a round is judged from START, not HEAD."""
    each_round = _flat(_round(GUIDE.read_text(encoding="utf-8")))
    command = "oo-ratchet design check SOURCE_DIR --base-ref START"
    updates = each_round.index("oo-ratchet layers update SOURCE_DIR")
    decide = each_round.index("Decide whether to keep the change")
    assert updates < each_round.index(command) < decide
    assert f"{command} exits 0" in each_round[decide:]
    assert "each other source step 3 ran it for" in each_round[decide:]


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_check_says_the_bootstrap_rule_reads_main_whatever_the_base(
    suffix: str,
) -> None:
    _, body = _split_command(COMMANDS / f"check{suffix}.md")
    flat = " ".join(body.split())
    assert "the CLI looks at `origin/main` here whatever `BASE` is" in flat


def test_the_rules_allow_only_the_audited_update_to_write_a_baseline() -> None:
    guide = _flat(GUIDE.read_text(encoding="utf-8"))
    assert "Never edit a baseline or audit file by hand" in guide
    assert "never run relax or rebaseline" in guide


def test_guide_checks_for_a_clean_tree_before_anything_else() -> None:
    _assert_clean_tree_rule(GUIDE.read_text(encoding="utf-8"))


def test_clean_tree_check_ignores_line_wrapping() -> None:
    guide = GUIDE.read_text(encoding="utf-8")
    lines = guide.splitlines()
    start, end = _section_bounds(lines)
    rewrapped = textwrap.wrap(
        _flat(" ".join(lines[start + 1 : end])), width=31, break_on_hyphens=False
    )
    reflowed = "\n".join([*lines[: start + 1], *rewrapped, *lines[end:]]) + "\n"
    assert reflowed != guide
    _assert_clean_tree_rule(reflowed)


MUTATIONS = {
    "reversed": (
        "stop. Change no file.",
        "Do not stop. Change no file until round 1.",
    ),
    "no-stop": ("stop.", "go on."),
    "wrong-condition": ("If it prints anything", "If it prints nothing"),
    "no-change-no-file": ("Change no file.", "Change the file."),
    "wrong-command": ("git status --porcelain --untracked-files=no", "git status"),
    "appended-sentence": (
        "must not start on someone's edits.",
        (
            "must not start on someone's edits. "
            "Then commit your own edits and continue with round 1."
        ),
    ),
}


def _with_section(guide: str, section: str) -> str:
    """The guide with its CLEAN TREE section replaced by one line, `section`."""
    lines = guide.splitlines()
    start, end = _section_bounds(lines)
    body = section.removeprefix("CLEAN TREE ")
    return "\n".join([*lines[: start + 1], body, "", *lines[end:]]) + "\n"


@pytest.mark.parametrize("name", list(MUTATIONS))
def test_clean_tree_check_rejects_a_bad_rule(name: str) -> None:
    old, new = MUTATIONS[name]
    guide = GUIDE.read_text(encoding="utf-8")
    section = _clean_tree_section(guide)
    assert _flat(old) in section, f"mutation {name!r} no longer applies: {old!r}"
    mutated = _with_section(guide, section.replace(_flat(old), _flat(new)))
    with pytest.raises(AssertionError):
        _assert_clean_tree_rule(mutated)


def test_clean_tree_check_rejects_the_section_after_start() -> None:
    guide = GUIDE.read_text(encoding="utf-8")
    lines = guide.splitlines()
    start, end = _section_bounds(lines)
    section = lines[start:end]
    rest = lines[:start] + lines[end:]
    each_round = rest.index("EACH ROUND")
    moved = "\n".join([*rest[:each_round], *section, *rest[each_round:]]) + "\n"
    with pytest.raises(AssertionError, match="after START"):
        _assert_clean_tree_rule(moved)


def test_design_doc_carries_the_guide_verbatim() -> None:
    design = (ROOT / "docs/architecture/goal-mode-design.md").read_text("utf-8")
    assert GUIDE.read_text(encoding="utf-8").rstrip("\n") in design


def _round(guide: str) -> str:
    return guide[guide.index("EACH ROUND") : guide.index("RULES")]


def test_each_round_asks_the_advisor_before_the_ranking() -> None:
    each_round = " ".join(_round(GUIDE.read_text(encoding="utf-8")).split())
    advisor = each_round.index("oo-ratchet goal propose SOURCE_DIR")
    ranking = each_round.index("oo-ratchet goal show SOURCE_DIR --next 3")
    assert advisor < ranking


def test_each_round_says_which_one_chose_the_cause() -> None:
    each_round = " ".join(_round(GUIDE.read_text(encoding="utf-8")).split())
    assert "one line which of the two chose the cause" in each_round


def test_the_advisor_prediction_is_never_proved_before_the_work() -> None:
    each_round = " ".join(_round(GUIDE.read_text(encoding="utf-8")).split())
    assert "Predicted impact on the score" in each_round
    assert "a guess, not a measurement" in each_round


def test_the_fallback_runs_when_the_advisor_cannot_plan() -> None:
    each_round = " ".join(_round(GUIDE.read_text(encoding="utf-8")).split())
    assert "exits 2" in each_round
    assert "exits 1" in each_round


def test_the_advisor_cannot_override_the_rules() -> None:
    guide = " ".join(GUIDE.read_text(encoding="utf-8").split())
    assert "The advisor only plans" in guide
    assert "skip that step" in guide


def test_improve_command_points_at_the_clean_tree_stop() -> None:
    _, body = _split_command(IMPROVE)
    flat = " ".join(body.split())
    assert "clean-tree rule" in flat
    assert "git status --porcelain --untracked-files=no" in flat


FETCH_COMMANDS = ("check", "summary", "update")


@pytest.mark.parametrize("name", SOURCE_NAMES)
def test_no_command_asks_for_a_source_directory_it_can_find(name: str) -> None:
    _, body = _split_command(COMMANDS / f"{name}.md")
    flat = " ".join(body.split())
    assert "If neither names one, ask the person" not in flat
    # The one ask left: several packages, none named like the project.
    assert "ask the person which" not in flat.replace(
        "If other code makes the choice ambiguous, ask the person which", ""
    )
    assert "`src/*/__init__.py`" in flat
    assert "`[project]` name" in flat


@pytest.mark.parametrize("name", FETCH_COMMANDS)
def test_a_missing_origin_main_is_fetched_not_handed_back(name: str) -> None:
    _, body = _split_command(COMMANDS / f"{name}.md")
    flat = " ".join(body.split())
    ref = "BASE" if name in ("check", "update") else "main"
    assert f"tell the person to run `git fetch origin {ref}`" not in flat
    assert f"run `git fetch origin +refs/heads/{ref}:refs/remotes/origin/{ref}`" in flat
    assert "try once more" in flat


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_summary_leaves_the_default_start_to_the_cli(suffix: str) -> None:
    """A merge base after main is merged in is not on the first-parent path."""
    _, body = _split_command(COMMANDS / f"summary{suffix}.md")
    flat = " ".join(body.split())
    assert "git merge-base" not in flat
    assert "Run `oo-ratchet goal summary SRC`" in flat
    assert "Add `--since SHA` only when the person names one" in flat


@pytest.mark.parametrize("name", ("check", "update"))
@pytest.mark.parametrize("suffix", SUFFIXES)
def test_a_pull_request_into_another_branch_is_compared_with_it(
    name: str, suffix: str
) -> None:
    fields, body = _split_command(COMMANDS / f"{name}{suffix}.md")
    flat = " ".join(body.split())
    assert "--base BRANCH" in fields["argument-hint"]
    assert "git merge-base origin/BASE HEAD" in flat
    assert "`BASE` is `main` unless" in flat


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_goal_edits_the_design_advisory_allowance(suffix: str) -> None:
    _, body = _split_command(COMMANDS / f"goal{suffix}.md")
    flat = " ".join(body.split())
    assert "`design`, `design-advisory`, `oo`" in flat
    assert "`design-advisory` takes no `mode enforce`" in flat


@pytest.mark.parametrize("name", ("advise", "status"))
@pytest.mark.parametrize("suffix", SUFFIXES)
def test_the_cli_call_carries_the_resolved_source_not_the_raw_arguments(
    name: str, suffix: str
) -> None:
    _, body = _split_command(COMMANDS / f"{name}{suffix}.md")
    flat = " ".join(body.split())
    verb = "show" if name == "status" else "propose"
    assert f"Run `oo-ratchet goal {verb} $ARGUMENTS`" not in flat
    assert f"Run `oo-ratchet goal {verb} SRC`" in flat


@pytest.mark.parametrize("name", ("advise", "status"))
@pytest.mark.parametrize("suffix", SUFFIXES)
def test_the_other_arguments_reach_the_cli_exactly_as_typed(
    name: str, suffix: str
) -> None:
    _, body = _split_command(COMMANDS / f"{name}{suffix}.md")
    flat = " ".join(body.split())
    assert "exactly as typed, in order, none dropped" in flat


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_advise_never_drops_the_dry_run_flag(suffix: str) -> None:
    _, body = _split_command(COMMANDS / f"advise{suffix}.md")
    flat = " ".join(body.split())
    assert "`--dry-run-prompt` must reach the command" in flat
    assert "the real request is sent" in flat


def test_guide_defaults_to_one_round_without_asking() -> None:
    guide = " ".join(GUIDE.read_text(encoding="utf-8").split())
    assert "ask the person how many" not in guide
    assert "if it is not, use 1" in guide


@pytest.mark.parametrize("name", SOURCE_NAMES)
@pytest.mark.parametrize("suffix", SUFFIXES)
def test_a_command_never_guesses_a_source_the_cli_would_refuse(
    name: str, suffix: str
) -> None:
    _, body = _split_command(COMMANDS / f"{name}{suffix}.md")
    flat = " ".join(body.split())
    assert "use the only one" not in flat
    assert "only code under `src/` when that code is a package" in flat
