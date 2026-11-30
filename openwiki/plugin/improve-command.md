---
type: "Reference"
title: "The oo-ratchet plugin and improve command"
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-11-30T10:53:43.594Z
sources:
  - id: openwiki-source-983ee1e3d7bec6683235a129
    resource: repo://plugin/.claude-plugin/plugin.json
  - id: openwiki-source-ffb6a3e10f91dd937409814a
    resource: repo://plugin/commands/improve.md
  - id: openwiki-source-0f6af6c5f732c3798e563653
    resource: repo://plugin/README.md
  - id: openwiki-source-dbb79dd4dabdaa01d8c9423b
    resource: repo://src/oo_ratchet/goal/cli.py
  - id: openwiki-source-0bfdd1749daed9ff662755ea
    resource: repo://tests/test_plugin_layout.py
generated: { by: "claude-code", at: "2026-11-30T10:53:43.594Z" }
---

# The oo-ratchet plugin and improve command

The repository ships a Claude Code plugin with exactly one slash command, `/oo-ratchet:improve --rounds N`. The command does not hold the working instructions itself. It runs `oo-ratchet goal guide` and follows the text that command prints, so the instructions always match the installed version of the tool.

Related pages: [Goal mode](../goal/goal-mode.md). The design note is `docs/architecture/oo-ratchet-plugin.md`.

## Layout

The plugin lives in `plugin/`, outside the Python source tree:

- `plugin/.claude-plugin/plugin.json` is the manifest: name `oo-ratchet`, a description, a `version` and the author `Punt Labs`. It declares no MCP server.
- `plugin/commands/improve.md` is the only command file.
- `plugin/README.md` and `plugin/LICENSE` ship with it.

`tests/test_plugin_layout.py` parses the real files. Among other things it checks that the commands directory holds only `improve.md`, that the plugin is not under `src/`, that `LICENSE` equals the repository's, and that no `plugin` directory exists inside the package source.

## Version coupling

The manifest `version` must equal `project.version` in `pyproject.toml`; `test_manifest_version_is_the_package_version` fails when they differ. A release therefore bumps both. `CLAUDE.md` and `docs/WORKFLOW.md` name `plugin/.claude-plugin/plugin.json` in their release steps, and a test checks that they do.

The plugin README says the plugin needs the `oo-ratchet` command-line tool on the `PATH`, at a release newer than 0.7.0 that contains `oo-ratchet goal guide`, installed with `uv tool install punt-oo-ratchet`.

## What the command does

The frontmatter of `improve.md` has three single-line keys: `description`, `argument-hint` (which documents `--rounds N`) and `allowed-tools`. The test parser rejects continuation lines, duplicate keys and flow or block values so that YAML cannot read more into a field than the parser sees.

The body tells the agent to:

- Treat `$ARGUMENTS` as the rounds. `--rounds N` caps how many causes get worked, one cause per round, one commit per round. If it is missing, not a whole number or less than 1, ask the person before doing anything else.
- Run `oo-ratchet goal guide`, read it in full, and follow it exactly with N set to the rounds. The clean-tree rule comes first: if `git status --porcelain --untracked-files=no` prints anything, stop without changing a file.
- If `goal` is not a known command, tell the person to run `uv tool upgrade punt-oo-ratchet` and stop. If `oo-ratchet` is not on the `PATH`, tell the person to install it and stop.
- Stage only the files a kept round changed, by explicit path (`git add PATH`), discard uncommitted edits with `git restore -- PATH`, and delete a file the round created with `rm PATH`, which the person approves when prompted.

The command never asks for a pull request, a push or a remote.

## The tool allowlist

`allowed-tools` pre-approves only these: `Bash(oo-ratchet goal:*)`, `git rev-parse`, `git status`, `git diff`, `git log`, `git add`, `git commit`, `git restore --`, the exact commands `make check`, `make lint`, `make test` and `make type`, and the file tools `Read`, `Edit`, `Write`, `Glob` and `Grep`. The tests enforce this as an exact allowlist:

- Only the `goal` command of `oo-ratchet` is allowed, because other gate commands such as `oo --rebaseline` rewrite the baseline and audit files the guide forbids editing.
- `git restore` is granted only in the `--` form, because other forms (`--source`, `--staged`) can write old content over the goal tables or a baseline.
- The make targets are exact matches, since trailing arguments could run other commands.
- Arbitrary executors (`uv`, `bash`, `python`, `env`, `gh`, `curl` and others), push, remote, config and reset operations, and MCP tools are rejected.

A further test runs every `oo-ratchet` command quoted in the command body against the real `goal --help` output, so a misspelled verb or flag fails.

## How the guide ships

The guide text is `src/oo_ratchet/goal/improve.md`, inside the Python package. `goal guide` reads it with `importlib.resources` (`resources.files("oo_ratchet.goal").joinpath("improve.md")`) and writes it to standard output, which is why the instructions match the installed version. Tests protect two things: the CLEAN TREE section must be exactly the expected rule and must come before START and EACH ROUND, with mutation tests that reject reversed or weakened wording; and the design document `docs/architecture/goal-mode-design.md` must contain the guide verbatim. The content of the guide is summarised in [Goal mode](../goal/goal-mode.md).
