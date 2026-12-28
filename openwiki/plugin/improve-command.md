---
type: "Reference"
title: "The oo-ratchet plugin and improve command"
description: "The Claude Code plugin: its eight commands, how they find the source and working directory, dev twins, tool allowlists, install and release coupling."
tags: [plugin, commands, release]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T23:41:38.428Z
sources:
  - id: openwiki-source-03ffc32a0ca502ab67c54b25
    resource: repo://install.sh
  - id: openwiki-source-983ee1e3d7bec6683235a129
    resource: repo://plugin/.claude-plugin/plugin.json
  - id: openwiki-source-276ebbfa6062f4adbf0230f6
    resource: repo://plugin/commands/advise.md
  - id: openwiki-source-38f342c50737cd015ad4ab22
    resource: repo://plugin/commands/check.md
  - id: openwiki-source-ffb6a3e10f91dd937409814a
    resource: repo://plugin/commands/improve.md
  - id: openwiki-source-7bbc9f0f134e1f452859ccc9
    resource: repo://plugin/commands/setup.md
  - id: openwiki-source-0f6af6c5f732c3798e563653
    resource: repo://plugin/README.md
  - id: openwiki-source-c8e5902f87e0ea565d7f3acc
    resource: repo://scripts/release-plugin.sh
  - id: openwiki-source-1075601fba7013359b12d81e
    resource: repo://scripts/restore-dev-plugin.sh
  - id: openwiki-source-dbb79dd4dabdaa01d8c9423b
    resource: repo://src/oo_ratchet/goal/cli.py
  - id: openwiki-source-ca58f260a892f18eb8a72af1
    resource: repo://src/oo_ratchet/setup/plugin.py
  - id: openwiki-source-73fa7a20bfec3bb21e342f5f
    resource: repo://tests/plugin/test_layout.py
  - id: openwiki-source-9b175e8f59223bc83fb2c2fc
    resource: repo://tests/scripts/test_install.py
  - id: openwiki-source-97a56f5982ee237460abf935
    resource: repo://tests/scripts/test_release_plugin.py
generated: { by: "claude-code", at: "2026-12-28T21:56:10.703Z" }
---

# The oo-ratchet plugin and improve command

The repository ships a Claude Code plugin with eight slash commands: `/oo-ratchet:setup`, `check`, `status`, `summary`, `update`, `goal`, `advise` and `improve`. Each wraps one verb of the `oo-ratchet` CLI and shows what it printed. Typing a command is the consent to run it. The loop command, `improve [--rounds N]`, does not hold the working instructions itself: it runs `oo-ratchet goal guide` and follows the text that command prints, so the instructions always match the installed version of the tool.

Related pages: [Goal mode](../goal/goal-mode.md), [The goal advisor](../goal/advisor.md), [status, install, uninstall, doctor and version](../operations/status-install-doctor.md). The design note is `docs/architecture/oo-ratchet-plugin.md`.

## Layout

The plugin lives in `plugin/`, outside the Python source tree:

- `plugin/.claude-plugin/plugin.json` is the manifest: a name, a description, a `version` and the author `Punt Labs`. Its description names no slash command, so it holds under either plugin name. It declares no MCP server. The name is `oo-ratchet-dev` in the working tree and `oo-ratchet` in a tagged release.
- `plugin/commands/` holds one file per command and a `-dev` twin of each (`improve-dev.md` and so on), sixteen files in all.
- `plugin/README.md` and `plugin/LICENSE` ship with it.

`tests/plugin/test_layout.py` parses the real files and accepts two states: the dev state of the working tree (manifest `oo-ratchet-dev`, every command with a `-dev` twin) and the swapped state of a tagged release commit (manifest `oo-ratchet`, no `-dev` file); a mixture of the two fails. Among other things it checks that the commands directory holds exactly the eight commands (and, in the dev state, their twins), that the plugin is not under `src/`, that `LICENSE` equals the repository's, and that no `plugin` directory exists inside the package source.

## The dev and production names

The plugin follows the Punt Labs hybrid layout (a CLI plus a plugin). Because the working tree's manifest is `oo-ratchet-dev`, a developer who launches `claude --plugin-dir plugin` gets `/oo-ratchet-dev:improve-dev` beside a marketplace `/oo-ratchet:improve`. Each `-dev` twin is generated from its production command: the body has every follow-up command renamed from `/oo-ratchet:NAME` to `/oo-ratchet-dev:NAME-dev` (so no `/oo-ratchet:` reference remains in a twin), the description gains a `[dev]` prefix, and one rule is added. The rule says to run `oo-ratchet doctor` first and read its `install` line, which must say `editable install of` this repository's root; if it says `not editable` or names another directory, the command tells the person to run `uv tool install --editable .` and stops. It does not take `oo-ratchet goal guide` as proof, because a release prints the same guide.

At release, `scripts/release-plugin.sh` swaps the manifest name to `oo-ratchet` and removes the `-dev` files from the tagged commit, and `scripts/restore-dev-plugin.sh` restores them on `main`. Both scripts are punt-kit's, copied verbatim; `tests/scripts/test_release_plugin.py` runs them against a throwaway git repository.

## Version coupling

The manifest `version` must equal `project.version` in `pyproject.toml`; `test_manifest_version_is_the_package_version` fails when they differ. A release therefore bumps both. A release is made through `punt release`, never by hand, and it bumps five files: `pyproject.toml`, `src/oo_ratchet/__init__.py`, `plugin/.claude-plugin/plugin.json`, `install.sh` and `uv.lock`. `CLAUDE.md` and `docs/WORKFLOW.md` name the manifest, the other version files, `uv.lock`, the phrase "through `punt release`" and "never by hand" in their release sections, and `tests/plugin/test_layout.py` checks that they do.

The plugin README says the plugin needs the `oo-ratchet` command-line tool on the `PATH`, at a release with the noun-verb commands (`oo-ratchet oo check`), because every command calls them; it installs the CLI with `uv tool install punt-oo-ratchet`, registers the plugin with `oo-ratchet install`, and checks both with `oo-ratchet doctor`, each a block of its own. `test_improve_tells_an_old_cli_to_upgrade` pins that sentence.

## The eight commands

| Command | Runs | Writes files |
| --- | --- | --- |
| `setup` | `layers suggest`, the first `update` of each gate (`suppressions`, `oo`, `coupling`, `layers`), then the goal tables checked with `goal show` | `pyproject.toml`, `.punt-labs/oo-ratchet/` |
| `check` | `oo check`, `coupling check`, `suppressions check` and `layers check`, each `--base-ref SHA --require-base`, then `design check --base-ref SHA`, then `goal show --base-ref SHA` | no |
| `status` | `goal show` | no |
| `summary` | `goal summary --since SHA` | no |
| `update` | `suppressions update`, `oo update --base-ref SHA`, `coupling update --base-ref SHA`, `layers update` | `.punt-labs/oo-ratchet/` |
| `goal` | `goal show`, then an edit of one goal table that never raises an allowance | `pyproject.toml` |
| `advise` | `goal propose`, passing `--cause ID`, `--dry-run-prompt` and `--shortlist` through as typed | no |
| `improve` | `goal guide`, then the loop it prints, which records each round's scores with each gate's `update` verb | source, tests, baselines and audit logs, `pyproject.toml` allowances, one commit per round |

`check` and `update` first run `git merge-base origin/main HEAD` and pass that SHA, as CI does. `check` also reads the branch with `git rev-parse --abbrev-ref HEAD`: on a `release/*` or `post-release/*` branch it adds `--allow-no-improvement` to `oo check` only, as CI does; on a detached `HEAD` it runs `oo check` without that flag, the stricter reading, and says that a release branch must be checked out by name to get the waiver. `setup` leaves a module that `layers suggest` lists under `# Unclassified:` unassigned, whatever its evidence says, and keeps the `layers` allowance at 0 while any module is unassigned, reporting setup as not complete. `check` runs `layers check` even with no ring table, and reports that failure as CI would. It calls a gate unchecked only when the gate prints `first-adoption bootstrap pass`. After the gates, whatever they reported, `check` runs `goal show --base-ref SHA` and reports it on a line of its own, because CI runs it too: exit 1 is a failed check (an enforced target is over its allowance), exit 2 is no answer, and a warning that the goal loosened is quoted. `advise` shows the plan and the "Code smells" lines as printed and says that both are the model's unchecked judgement; a plan can be printed with exit 1 when only the smell review got no answer. No command pre-approves or asks for `relax` or `rebaseline`, so no command can loosen a gate.

## How every command finds the source and where it runs

When the arguments name no source and `[tool.oo-ratchet]` declares both `roots` and `namespace`, a command leaves the source out so the CLI scans every root. Otherwise it takes the directory the `Makefile` passes to `oo-ratchet`, or the package under `src/` that can be told apart. Each command states one working directory for its `oo-ratchet` and `git` calls: the directory of the `pyproject.toml` declaring `roots`, or else the root of the checkout holding the source. `setup`, `goal` and `update` read and edit the `pyproject.toml` the CLI reads, the nearest one above the source; a git submodule does not end that search.

## The improve command

The frontmatter of `improve.md` has three single-line keys: `description`, `argument-hint` (`[SRC] [--rounds N]`) and `allowed-tools`. The test parser rejects continuation lines, duplicate keys and flow or block values so that YAML cannot read more into a field than the parser sees.

The body tells the agent to:

- Treat `SRC`, when given, as the package directory; it replaces `SOURCE_DIR` everywhere in the guide. With none, find it as above, and drop `SOURCE_DIR` from the guide's commands when the source is left out.
- `--rounds N` caps how many causes get worked, one cause per round, one commit per round. If it is missing, not a whole number or less than 1, use 1 and say so, without asking.
- Run `oo-ratchet goal guide`, read it in full, and follow it exactly with N set to the rounds. The clean-tree rule comes first: if `git status --porcelain --untracked-files=no` prints anything, stop without changing a file.
- If `goal` is not a known command, tell the person to run `uv tool upgrade punt-oo-ratchet` and stop. If `oo-ratchet` is not on the `PATH`, tell the person to install it and stop.
- Stage only the files a kept round changed, by explicit path (`git add PATH`), discard uncommitted edits with `git restore -- PATH`, and delete a file the round created with `rm PATH`, which the person approves when prompted.

The command never asks for a pull request, a push or a remote. Each round of the loop first asks the advisor (`oo-ratchet goal propose`) and falls back to the ranking (`goal show --next 3`) if the advisor has no key or no usable plan; it says which of the two chose the cause.

## The tool allowlists

Each command's `allowed-tools` is pinned exactly by `tests/plugin/test_layout.py` (`EXPECTED_TOOLS`), as noun-verb prefixes such as `Bash(oo-ratchet oo check:*)`. A command may run only the `oo-ratchet` verbs it needs; only `setup`, `update` and `improve` (the `WRITERS`) may hold an `update` verb. The `improve` command pre-approves `oo-ratchet goal`, the four gates' `update` verbs (`oo`, `coupling`, `suppressions`, `layers`), `git rev-parse`, `git status`, `git diff`, `git log`, `git add`, `git commit`, `git restore --`, the exact commands `make check`, `make lint`, `make test` and `make type`, and the file tools. The tests enforce these rules:

- No command pre-approves or mentions a loosening verb: an `oo-ratchet <noun> relax` or `rebaseline` anywhere in a command's tools or body fails, because those verbs rewrite the baseline and audit files. A bare noun prefix (`Bash(oo-ratchet oo:*)`) is rejected for the same reason: it would reach them.
- `git restore` is granted only in the `--` form, because other forms (`--source`, `--staged`) can write old content over the goal tables or a baseline.
- The make targets are exact matches, since trailing arguments could run other commands.
- Arbitrary executors (`uv`, `bash`, `python`, `env`, `gh`, `curl` and others), `git push`, `git remote`, `git config`, `git reset`, and MCP tools are rejected.

A further test runs every `oo-ratchet` command quoted in each command body against the real `--help` output, so a misspelled noun, verb or flag fails.

## doctor, install and install.sh

`oo-ratchet doctor [--json]` checks the installation; `oo-ratchet install` registers this plugin with `claude plugin` commands; see [status, install, uninstall, doctor and version](../operations/status-install-doctor.md). The README gives a pinned one-line installer (`curl ... /<sha>/install.sh | sh`, a release commit SHA rather than a branch). `install.sh` installs the pinned `punt-oo-ratchet` (its `VERSION` line) with `uv tool install`, then runs `oo-ratchet install` (or `oo-ratchet install --no-plugin` when the plugin is skipped) and `oo-ratchet doctor`, and exits 1 when either failed. The marketplace registration and the SSH probe live in `oo-ratchet install`, whose probe uses `StrictHostKeyChecking=yes`, so an unknown host falls back to HTTPS instead of being added to `known_hosts`. `punt release` bumps the `VERSION` line, and `tests/scripts/test_install.py` runs the script against stub programs in a scratch home.

## How the guide ships

The guide text is `src/oo_ratchet/goal/improve.md`, inside the Python package. `goal guide` reads it with `importlib.resources` (`resources.files("oo_ratchet.goal").joinpath("improve.md")`) and writes it to standard output, which is why the instructions match the installed version. Tests protect three things: the CLEAN TREE section must be exactly the expected rule and must come before START and EACH ROUND, with mutation tests that reject reversed or weakened wording; each round must ask the advisor before the ranking and say which one chose; and the design document `docs/architecture/goal-mode-design.md` must contain the guide verbatim. The content of the guide is summarised in [Goal mode](../goal/goal-mode.md).
