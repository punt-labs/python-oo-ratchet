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


def test_plugin_manifest_declares_improve_command() -> None:
    manifest = _manifest()
    assert manifest["name"] == "oo-ratchet-dev"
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


def test_every_command_file_is_the_improve_command_or_its_dev_twin() -> None:
    assert [p.name for p in sorted(COMMANDS.iterdir())] == [
        "improve-dev.md",
        "improve.md",
    ]


def test_the_dev_twin_is_the_improve_command_marked_as_dev() -> None:
    """The working tree is the dev namespace; the twin runs the installed binary.

    The release script removes every `*-dev.md` from the tagged commit, so the
    marketplace plugin carries only `improve.md`. The twin may use the binary
    name only because the dev install is editable (punt-kit plugins.md), so its
    body is the improve body plus the rule that says so.
    """
    dev_fields, dev_body = _split_command(COMMANDS / "improve-dev.md")
    fields, body = _split_command(IMPROVE)
    assert dev_body.startswith(body)
    rule = dev_body[len(body) :]
    assert "editable install of this checkout" in rule
    assert "uv tool install --editable ." in rule
    assert dev_fields["description"] == f"[dev] {fields['description']}"
    assert {k: v for k, v in dev_fields.items() if k != "description"} == {
        k: v for k, v in fields.items() if k != "description"
    }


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


def _assert_entry_is_allowed(tool: str) -> None:
    if tool in FILE_TOOLS:
        return
    words, exact = _bash_entry(tool)
    assert words, tool
    head = words[0]
    assert head not in ARBITRARY_EXECUTORS, f"runs arbitrary commands: {tool}"
    if head == "oo-ratchet":
        # Only the goal command: `oo oo --rebaseline` and the like rewrite the
        # baseline and audit files the guide forbids editing.
        assert words == ["oo-ratchet", "goal"] and not exact, tool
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


def test_improve_allowed_tools_are_an_exact_allowlist() -> None:
    fields, _ = _split_command(IMPROVE)
    tools = _tools(fields)
    assert "Bash(oo-ratchet goal:*)" in tools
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
        "Bash(make check:*)",
        "Bash(make lint LINTER=x)",
        "Bash(oo-ratchet:*)",
        "Bash(oo-ratchet oo:*)",
        "Bash(oo-ratchet goal)",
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


def _usage_by_verb(capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    """Map each `goal` verb to its usage line, read from `goal --help`."""
    with pytest.raises(SystemExit):
        GATES["goal"](["--help"])
    usage: dict[str, str] = {}
    for line in capsys.readouterr().out.splitlines():
        match = re.search(r"oo-ratchet goal (\w+)", line)
        if match:
            usage[match.group(1)] = line
    return usage


def _assert_commands_are_real(body: str, capsys: pytest.CaptureFixture[str]) -> None:
    commands = _commands(body)
    assert commands
    for words in commands:
        assert words[0] in GATES, words
        if words[0] == "goal":
            usage = _usage_by_verb(capsys)
            assert words[1] in usage, f"unknown goal verb in {words}"
            known = _known_flags(usage[words[1]])
            rest = words[2:]
        else:
            with pytest.raises(SystemExit):
                GATES[words[0]](["--help"])
            known = _known_flags(capsys.readouterr().out)
            rest = words[1:]
        for word in rest:
            if word.startswith("-") and word not in PLACEHOLDER_FLAGS:
                assert word in known, f"{words[0]}: unknown flag {word}"


def test_every_plugin_oo_ratchet_command_is_real(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, body = _split_command(IMPROVE)
    _assert_commands_are_real(body, capsys)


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
    with pytest.raises(AssertionError, match="unknown goal verb"):
        _assert_commands_are_real(body.replace("goal guide", "goal guid"), capsys)


def test_command_check_rejects_a_flag_the_verb_lacks(
    capsys: pytest.CaptureFixture[str],
) -> None:
    body = "Run `oo-ratchet goal guide --since x`.\n"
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


def test_improve_asks_for_a_bad_rounds_value() -> None:
    _, body = _split_command(IMPROVE)
    assert "is not a whole number, or is less than 1" in " ".join(body.split())


def test_improve_tells_an_old_cli_to_upgrade() -> None:
    _, body = _split_command(IMPROVE)
    assert "`goal` is not a known command" in body
    assert "`uv tool upgrade punt-oo-ratchet`" in body
    readme = (PLUGIN / "README.md").read_text(encoding="utf-8")
    assert "newer than 0.7.0" in readme


@pytest.mark.parametrize("doc", ["CLAUDE.md", "docs/WORKFLOW.md"])
def test_release_docs_name_the_plugin_manifest(doc: str) -> None:
    text = (ROOT / doc).read_text(encoding="utf-8")
    assert "plugin/.claude-plugin/plugin.json" in text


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


def test_improve_command_points_at_the_clean_tree_stop() -> None:
    _, body = _split_command(IMPROVE)
    flat = " ".join(body.split())
    assert "clean-tree rule" in flat
    assert "git status --porcelain --untracked-files=no" in flat
