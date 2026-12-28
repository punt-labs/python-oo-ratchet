---
type: "Reference"
title: "Architecture overview"
description: "How an oo-ratchet noun-verb command reaches a gate, the shared GateCommand run, the core package, the tool commands, and the four rings the package enforces on itself."
tags: [architecture, cli, layers]
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T23:41:38.428Z
sources:
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
  - id: openwiki-source-df48573e9435d2373cb62c49
    resource: repo://src/oo_ratchet/__main__.py
  - id: openwiki-source-271308f6d7956b7a14f45b3e
    resource: repo://src/oo_ratchet/cli_run.py
  - id: openwiki-source-fa036f0db296c978c472e073
    resource: repo://src/oo_ratchet/cli_verbs.py
  - id: openwiki-source-65d43ffdd4e676acd85f3b76
    resource: repo://src/oo_ratchet/commands.py
  - id: openwiki-source-013f0294eda7d79c0eec0334
    resource: repo://src/oo_ratchet/core/adapters/containment.py
  - id: openwiki-source-1d4ae46cb9187d3963c05ee1
    resource: repo://src/oo_ratchet/design/cli.py
  - id: openwiki-source-3487167776443220762bb37a
    resource: repo://src/oo_ratchet/doctor/cli.py
  - id: openwiki-source-0a35193015edde948ce2df70
    resource: repo://src/oo_ratchet/doctor/probes.py
  - id: openwiki-source-8843eebf95129d9735b5c1af
    resource: repo://src/oo_ratchet/doctor/results.py
  - id: openwiki-source-2bda541c422d25ec320a33e9
    resource: repo://src/oo_ratchet/gate_command.py
  - id: openwiki-source-6c15464dfe5ec0975f581d2d
    resource: repo://src/oo_ratchet/gates.py
  - id: openwiki-source-dbb79dd4dabdaa01d8c9423b
    resource: repo://src/oo_ratchet/goal/cli.py
  - id: openwiki-source-e9ec71ef6555bba8611ce62f
    resource: repo://src/oo_ratchet/goal/suppressed.py
generated: { by: "claude-code", at: "2026-12-28T23:41:38.428Z" }
---

# Architecture overview

`punt-oo-ratchet` ships one command, `oo-ratchet`, that runs quality gates over a Python package. This page explains how the package is organised: how a command line reaches a gate, what lives in each gate's subpackage, and the four-ring layout the package enforces on itself.

Related pages: [Quickstart](../quickstart.md), [The noun-verb command tree](command-tree.md), [Source selection](source-selection.md), [status, install, uninstall, doctor and version](../operations/status-install-doctor.md), [The layers gate](../gates/layers.md).

## From command line to gate

`oo-ratchet <noun> <verb> [SRC ...] [options]` starts in `main(argv)` in `src/oo_ratchet/__main__.py`, which runs a Typer app. The nouns are the gates named in `GATES` (`src/oo_ratchet/gates.py`): `oo`, `coupling`, `suppressions`, `design`, `layers` and `goal`. Each gate's `cli.py` defines a `Noun` and its `app`:

| Noun | Module | Verbs |
| --- | --- | --- |
| `oo` | `oo_ratchet.oo.cli` | `show`, `check`, `update`, `reconcile`, `audit`, `rebaseline`, `relax`, `log` |
| `coupling` | `oo_ratchet.coupling.cli` | `show`, `check`, `update`, `rebaseline`, `relax`, `log` |
| `suppressions` | `oo_ratchet.suppression.cli` | `show`, `check`, `update`, `rebaseline`, `relax`, `log` |
| `design` | `oo_ratchet.design.cli` | `list`, `diff`, `check` |
| `layers` | `oo_ratchet.layers.cli` | `show`, `check`, `update`, `suggest` |
| `goal` | `oo_ratchet.goal.cli` | `show`, `summary`, `propose`, `guide` |

Next to the gates sit five tool commands in the `Installation` help panel: `status` (`status/`), `install` and `uninstall` (`setup/`), `doctor` (`doctor/`) and `version`. `COMMANDS` (`src/oo_ratchet/commands.py`) is `GATES` plus `status`, `install`, `uninstall` and `doctor`: the commands that record a usage event. `version` is not in it. Adding a gate means adding it to `GATES` and adding its noun to `__main__.py`.

How the tree is assembled, how the global `--json`, `-v` and `-q` flags merge, what stdout holds and which exit code each outcome gets is on [The noun-verb command tree](command-tree.md). In short: 0 passes, 1 fails a check or had no verdict, 2 is a usage or input error, 130 an interrupt.

## The shared gate run

Every verb of `oo`, `coupling`, `suppressions`, `layers` and `goal` ends in `GateCommand.main` (`src/oo_ratchet/gate_command.py`); `design` runs through its own `DesignOutput` instead. `GateCommand`:

1. Refuses a source that does not exist (`Not found: <src>`, exit 2).
2. For an action that judges or writes, holds the source and every named file to the repository: `Containment.require` (`core/adapters/containment.py`) refuses one that leads outside it, following links; a nested repository, submodule or linked worktree counts as outside. See [Source selection](source-selection.md).
3. Picks the gate's mode from its `[tool.oo-ratchet.<gate>]` table (`GateMode.choose`). A `ModeError`, `BoundaryError` or missing source exits 2. `goal` runs with an empty gate name and always enforces.
4. Builds the gate and runs it. A `StateError` (unreadable baseline, audit or git state) becomes a `NoVerdictError`: a `FAIL:` line and exit 1 in text, `{"error": ...}` under `--json`, never a traceback.
5. Prints the report. When the project sets `mode = "advise"`, a measured failure from `check` exits 0 and the report says it was held back.

Standard output carries only reports and `--json` output. Diagnostics go to `~/.punt-labs/oo-ratchet/logs/oo-ratchet.log`, and warnings and errors also go to standard error.

## The per-gate subpackages

Each gate is a subpackage under `src/oo_ratchet/`: `oo`, `coupling`, `suppression`, `design`, `layers` and `goal`. They share a recurring shape. `cli.py` declares the noun and its verbs. A scorer, scanner or metrics module measures the tree. Baseline, audit and git modules read state and the base commit; the per-gate wiring (`oogate`, `metricgate`, `tallygate`, `edgegate`) lives in `core/adapters`. A ratchet or compare module decides the verdict; bless, relax and writer modules perform the audited writes; report and outcome modules render the result.

The source files are chosen the same way for every gate; see [Source selection](source-selection.md).

`doctor` (`doctor/cli.py`) runs `probe_results` (`doctor/probes.py`): Python, the installed package, whether the install is editable (`editable install of <checkout>` or `not editable`, from `direct_url.json`), git, `uv`, Claude Code, the repository's `pyproject.toml` and goal tables, state files left at the repository root, and the advisor key. The project checks run only where the working directory holds a `pyproject.toml`. `Diagnosis` (`doctor/results.py`) prints one line per check and exits 1 only when a required check fails.

## The core package

`src/oo_ratchet/core/` holds the shared contract of the gates, split into three subpackages:

- `core/domain`: pure types and rules such as gaps, causes, ranking, metrics, verdicts, findings, layer tables, plan limits and goal specifications. It also holds `parsing.py`, the one place that decides a module Python cannot build a syntax tree for is a syntax error; the commit-history rules behind `shotgun-surgery` (`commitgraph.py`, `cochange.py`, `cochangepolicy.py`); and the shortlist rules of the advisor's smell review (`smell_shortlist.py` and the modules it calls).
- `core/application`: operations over ports, such as the gate policy, check and update operations, base resolution and blessing, edge and tally operations, goal checks, the advisor's survey and planner, and its smell review (`smellreview.py`). `baserecord.py` decides what a file with no base row is compared with.
- `core/adapters`: implementations of those ports: git (`gitrepo`, `gitprocess`), JSON and audit stores, state file locations, gate wiring and views, the OpenAI text adapter, the commit-history reader (`commitlog.py`, `commithistory.py`), the base-commit scorer (`basescores.py`) and the smell review's wiring and output (`smellsession.py`, `smellview.py`).

## The four rings the package enforces on itself

The package declares a `[tool.oo-ratchet.layers]` table in `pyproject.toml` and checks itself with the `layers` gate and the `design` check. The fixed four-ring form names `entry`, `adapters`, `application` and `domain`. Each ring is a list of module name patterns:

- `entry` holds the package root, `__main__`, `gates`, `commands`, the CLI modules `cli_options`, `cli_run` and `cli_verbs`, logging, usage and telemetry settings, every `*.cli` module, `gate_command`, `gate_options`, `design.output`, and a few goal modules (`goal`, `goal.summaryrun`, `goal.proposerun`).
- `adapters` holds modules by role name across packages (`*.gitio`, `*.baseline`, `*.audit`, `*.report`, `*.outcome`, `*.output`, `*.tree` and similar), the source-selection modules (`source_set`, `sources`, `source_history`), several `goal` flow modules, `doctor.probes` and `setup.process` (the modules that read the machine or run processes), and everything under `oo_ratchet.core.adapters`.
- `application` holds `oo_ratchet.core.application.*`, `setup.plugin`, and role-named modules such as `*.ratchet`, `*.compare`, `*.bless`, `*.relax`, `*.writer`, `*.scan` and the shadow scan and report modules.
- `domain` holds the core packages and the pure per-gate packages (`oo`, `coupling`, `design`, `layers`, `suppression`), `doctor`, `status` and `setup`. A module in a domain package that performs IO is reported by the `domain-io` design rule. A root-level module that appears in no row is unlayered.

The gate lets a ring import only what the fixed form allows; the `layers` gate keeps a baseline of forbidden import edges that may only shrink, and this package's baseline is empty. Details are in [The layers gate](../gates/layers.md) and `docs/LAYERS.md`.

## Goal target for the package itself

`pyproject.toml` also declares `[tool.oo-ratchet.goal.*]` tables for every check. Only `layers` is enforced. The `design`, `oo`, `coupling` and `suppressions` tables set `mode = "advise"` and `design-advisory` sets no mode. Every allowance is 0 gaps, so every check is met only with no gaps at all. A `[tool.oo-ratchet.goal.suppressions.accept]` table names the per-file ignores the package keeps on purpose (`S101` and `S603` in `tests/*`, `S603` in `core/adapters/gitprocess.py`); those pairs are not counted as gaps. See [Goal mode](../goal/goal-mode.md).
