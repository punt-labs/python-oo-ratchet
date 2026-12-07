---
type: "Reference"
title: "Quickstart"
description: "What oo-ratchet is, its gates, how to build and check this repository, and where to read more."
tags: [quickstart, overview]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-07T07:56:11.515Z
sources:
  - id: openwiki-source-a2371d6362e5db4bc834ad03
    resource: repo://CLAUDE.md
  - id: openwiki-source-03ffc32a0ca502ab67c54b25
    resource: repo://install.sh
  - id: openwiki-source-012f2c78e3b1446dfc35803f
    resource: repo://Makefile
  - id: openwiki-source-7bbc9f0f134e1f452859ccc9
    resource: repo://plugin/commands/setup.md
  - id: openwiki-source-0f6af6c5f732c3798e563653
    resource: repo://plugin/README.md
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
  - id: openwiki-source-23775c3de52f3ab95a13cb8b
    resource: repo://README.md
  - id: openwiki-source-c8e5902f87e0ea565d7f3acc
    resource: repo://scripts/release-plugin.sh
  - id: openwiki-source-65d43ffdd4e676acd85f3b76
    resource: repo://src/oo_ratchet/commands.py
  - id: openwiki-source-7e3c7fed6d8378410b7cbb4e
    resource: repo://src/oo_ratchet/core/adapters/statefiles.py
  - id: openwiki-source-3487167776443220762bb37a
    resource: repo://src/oo_ratchet/doctor/cli.py
  - id: openwiki-source-6c15464dfe5ec0975f581d2d
    resource: repo://src/oo_ratchet/gates.py
  - id: openwiki-source-a0331bf8ace673748c4cfaed
    resource: repo://src/oo_ratchet/oo/thresholds.py
  - id: openwiki-source-fd21b2349f1600604d4e15ce
    resource: repo://src/oo_ratchet/suppression/patterns.py
  - id: openwiki-source-4d00baa2e8ea6e14fad7bbaf
    resource: repo://tests/layers/__init__.py
  - id: openwiki-source-e7aab793bc197abd47fe742d
    resource: repo://tests/oo/__init__.py
  - id: openwiki-source-305249d74f156062a5ddca47
    resource: repo://tests/plugin/__init__.py
generated: { by: "claude-code", at: "2026-12-07T07:56:11.515Z" }
---

# Quickstart

`punt-oo-ratchet` (the PyPI package; its version is in `pyproject.toml`; Python 3.13 or newer) ships one command-line tool, `oo-ratchet`. It runs quality gates over a Python package. A ratchet here is a gate that compares the current source against a committed baseline, or against a scan of the base commit, and fails if quality got worse.

This repository also runs its own gates on itself. Source is `src/oo_ratchet/`, the user-facing docs are `README.md` and `docs/`, and `CLAUDE.md` is the working guide for agents.

## The command

`oo-ratchet <gate> <src> [flags]` dispatches on the first argument. The gate names are `oo`, `coupling`, `suppressions`, `design`, `layers` and `goal`. The entry point is `oo_ratchet.__main__:main`, and the name-to-function table is `COMMANDS` in `src/oo_ratchet/commands.py`: the `GATES` of `src/oo_ratchet/gates.py` plus `doctor`. See [Architecture overview](architecture/overview.md) and [Source selection](architecture/source-selection.md).

| Gate | What it does | Page |
| --- | --- | --- |
| `oo` | Must-improve: no OO metric regresses on a touched file and at least one improves, unless every touched file already meets all eight targets. | [The oo gate](gates/oo.md) |
| `coupling` | Regression-only: efferent coupling, public names, import cycles and LCOM per file. | [The coupling gate](gates/coupling.md) |
| `suppressions` | Regression-only: the total of `noqa`, `type: ignore`, `pylint: disable`, `pyright: ignore`, file-level directives and Ruff per-file-ignores. | [The suppressions gate](gates/suppressions.md) |
| `layers` | A baseline of forbidden import edges that may only shrink, over a four-ring table in `pyproject.toml`. | [The layers gate](gates/layers.md) |
| `design` | Advisory design smells; with `--base-ref REF --enforce` an added finding of a gate-capable rule exits 1. | [The design check](gates/design.md) |
| `goal` | How far the package is from the target in `[tool.oo-ratchet.goal]`, with `show`, `summary`, `propose` and `guide`. | [Goal mode](goal/goal-mode.md), [The goal advisor](goal/advisor.md) |

`oo-ratchet doctor [--json]` is not a gate: it checks the installation (Python, the package, whether the install is editable, git, `uv`, Claude Code, the repository's configuration and the advisor key) and exits 1 when a required check fails.

The Claude Code plugin in `plugin/` adds eight slash commands, `/oo-ratchet:setup`, `check`, `status`, `summary`, `update`, `goal`, `advise` and `improve`; `install.sh` installs the CLI and the plugin; the README gives a one-line `curl` of it pinned to a commit SHA. To adopt the tool in a repository, run `/oo-ratchet:setup [SRC]`: it drafts the four-ring `[tool.oo-ratchet.layers]` table from `oo-ratchet layers --suggest`, writes the first `suppressions`, `oo` and `coupling` baselines into `.punt-labs/oo-ratchet/` and the `layers` baseline only when every module is assigned to a ring, adds the `[tool.oo-ratchet.goal.*]` tables and reports `oo-ratchet goal show`. `/oo-ratchet:status` then shows the distance to the goal and `/oo-ratchet:improve` works it down. See [The plugin and improve command](plugin/improve-command.md).

## Make targets

Always use `make` targets; Python 3.13+ is managed by `uv` (`uv sync` installs).

```text
make check            # lint type test check-oo check-coupling check-suppressions
                      # check-layers check-design check-goal
make format           # ruff format (rewrites files)
make lint             # ruff check + ruff format --check (src tests evals)
make type             # mypy --strict on src+tests, pyright on tests+evals,
                      # plus a separate mypy run per evals/design/*/{bad,good}
make test             # full suite: pytest -m "" (includes real-git `slow` tests)
```

The Makefile also defines `check-oo`, `update-oo`, `check-coupling`, `update-coupling`, `check-suppressions`, `update-suppressions`, `check-layers`, `update-layers`, `check-design`, `check-goal`, `build` and `clean`. To check a branch as CI does, get the merge base with `git merge-base origin/main HEAD` and pass it:

```text
make check-oo OO_BASE="--base-ref <sha> --require-base"
make check-coupling COUPLING_BASE="--base-ref <sha> --require-base"
make check-suppressions SUPPRESSION_BASE="--base-ref <sha> --require-base"
make check-layers LAYERS_BASE="--base-ref <sha> --require-base"
make check-design DESIGN_BASE="--base-ref <sha>"
```

After editing source, run `make update-oo` and `make update-coupling` with the same base and commit the rewritten baseline and audit files with the change. `make check-goal` takes `GOAL_BASE="--base-ref <sha>"`. See [Testing and self-ratcheting](workflow/testing.md) and [State files, CI and release](workflow/state-files-and-release.md).

## Rules a contributor meets first

- New code must meet all eight OO targets (`src/oo_ratchet/oo/thresholds.py`): encapsulation ratio at least 1.0, average parameters at most 4, maximum complexity at most 10, average complexity at most 5, at most 400 code lines per module, no explicit `__init__` on non-dataclass classes, no public `self.x` assignments, and `from __future__ import annotations` in every module. Classes here construct in `__new__` with private, class-level-annotated fields.
- Adding a lint or type suppression fails the suppressions gate unless the same change removes one.
- A forbidden import cannot be baselined; fix the import.
- A gate judges and records only its own repository: judging and writing actions refuse paths outside it.
- stdout carries only gate reports and `--json` output. Diagnostics go to a log file under the home directory, and the `T20` lint rule forbids `print` in `src/`.
- The baseline and audit file formats are a compatibility contract with adopter repositories.

## Where things live

- `.punt-labs/oo-ratchet/`: the committed baselines and audit logs of the `oo`, `coupling`, `suppressions` and `layers` gates, never the project root. A gate run moves legacy root files (`.oo-baseline.json` and the rest) here by itself.
- `src/oo_ratchet/<gate>/`: one subpackage per gate (`oo`, `coupling`, `suppression`, `design`, `layers`, `goal`), and `src/oo_ratchet/doctor/` for `doctor`.
- `src/oo_ratchet/core/{domain,application,adapters}/`: the shared core built as rings.
- `src/oo_ratchet/source_set.py`, `sources.py`, `source_history.py`, `source_archive.py`: how source is selected and reproduced at a base commit.
- `docs/REFERENCE.md`, `docs/LAYERS.md`, `docs/DESIGN.md`, `docs/CONFIGURING.md`: the specifications and the user setup guide. `docs/WORKFLOW.md` is how work moves in this repository.
- `evals/design/`: seeded bad and good packages for the design scanner.
- `tests/`: the test suite, in directories that mirror the source (`tests/oo/`, `tests/coupling/`, `tests/suppression/`, `tests/design/`, `tests/layers/`, `tests/goal/`, `tests/doctor/`, `tests/plugin/`, `tests/scripts/`, and `tests/core_real/` for golden equivalence tests); root-module tests and shared helpers stay in `tests/`.
- `plugin/`: the Claude Code plugin (eight commands and their `-dev` twins). `scripts/` holds the release and restore scripts, and `install.sh` installs the CLI and plugin. A release is made with `punt release`, never by hand, started with `make release VERSION=X.Y.Z`; see [State files, CI and release](workflow/state-files-and-release.md).

## Wiki pages

- [Architecture overview](architecture/overview.md)
- [Source selection and namespaces](architecture/source-selection.md)
- [The oo gate](gates/oo.md)
- [The coupling gate](gates/coupling.md)
- [The suppressions gate](gates/suppressions.md)
- [The layers gate](gates/layers.md)
- [The design check](gates/design.md)
- [Goal mode](goal/goal-mode.md)
- [The goal advisor](goal/advisor.md)
- [The plugin and improve command](plugin/improve-command.md)
- [State files, CI and release](workflow/state-files-and-release.md)
- [Testing and self-ratcheting](workflow/testing.md)
