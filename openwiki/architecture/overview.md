---
type: "Reference"
title: "Architecture overview"
description: "How an oo-ratchet command line reaches a gate, the shared gate command flow, the core package and the four rings the package enforces on itself."
tags: [architecture, cli, layers]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-07T20:01:01.217Z
sources:
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
  - id: openwiki-source-df48573e9435d2373cb62c49
    resource: repo://src/oo_ratchet/__main__.py
  - id: openwiki-source-65d43ffdd4e676acd85f3b76
    resource: repo://src/oo_ratchet/commands.py
  - id: openwiki-source-013f0294eda7d79c0eec0334
    resource: repo://src/oo_ratchet/core/adapters/containment.py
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
  - id: openwiki-source-8209059b8d843fa2d2bf8422
    resource: repo://src/oo_ratchet/oo/cli.py
  - id: openwiki-source-bdc78bd7c5e3f0fbcf9df7ff
    resource: repo://tests/test_dispatcher.py
generated: { by: "claude-code", at: "2026-12-07T20:01:01.217Z" }
---

# Architecture overview

`punt-oo-ratchet` ships one command, `oo-ratchet`, that runs quality gates over a Python package. This page explains how the package is organised: how a command line reaches a gate, what lives in each gate's subpackage, and the four-ring layout the package enforces on itself.

Related pages: [Quickstart](../quickstart.md), [Source selection](source-selection.md), [The layers gate](../gates/layers.md).

## From command line to gate

`oo-ratchet <gate> <src> [flags]` starts in `src/oo_ratchet/__main__.py`. A `Dispatcher` object takes the first argument. It answers help and `version` itself (below); any other first word it looks up in `COMMANDS`, a dict defined in `src/oo_ratchet/commands.py`. `COMMANDS` is `GATES` (defined in `src/oo_ratchet/gates.py`) plus `doctor`, which checks the installation and is not a ratchet gate. `GATES` maps six names to six `main` functions:

| Name | Gate module |
| --- | --- |
| `oo` | `oo_ratchet.oo.cli` |
| `coupling` | `oo_ratchet.coupling.cli` |
| `suppressions` | `oo_ratchet.suppression.cli` |
| `design` | `oo_ratchet.design.cli` |
| `layers` | `oo_ratchet.layers.cli` |
| `goal` | `oo_ratchet.goal.cli` |

`doctor` is `oo_ratchet.doctor.cli`: its `Probes` (`doctor/probes.py`) check Python, the installed package, whether the install is editable (an `install` line that reads `editable install of <checkout>` or `not editable`, from the package's `direct_url.json`), git, `uv`, Claude Code, the repository's configuration, state files left at the repository root (a warning that the next gate run moves them into `.punt-labs/oo-ratchet/`) and the advisor key, and a `Diagnosis` (`doctor/results.py`) prints one line per check and exits 1 only when a required check fails. Adding a gate means adding it to `GATES` and to the `Dispatcher.USAGE` text; adding a command that is not a gate, and that runs with the diagnostic log and a usage event as `doctor` does, means adding it to `COMMANDS`. `version` is not in `COMMANDS`: it is a built-in of the `Dispatcher`, answered before the log opens.

The `Dispatcher` answers two things itself, before it opens the diagnostic log or starts a usage event:

- No argument, `-h` or `--help` prints the usage to standard output and exits 0.
- `version` prints `oo-ratchet <version>`, and `version --json` prints one object, `{"name": "oo-ratchet", "version": ...}`. `version -h` prints its help (the usage line, what the command prints and the shape of the `--json` object) and exits 0. Any other argument exits 2 with the usage line on standard error, and under `--json` it also prints one `{"error": ...}` object. There is no `--version` flag: it is an unknown command.

An unknown first word prints `unknown command` with the usage and exits 2, also before any log or usage event. For a recognized command, the `Dispatcher` does two things around the call:

- It configures the diagnostic log through `DiagnosticLog`. If the log cannot be opened it exits 2.
- It wraps the run in a usage event (`Usage`, with `TelemetrySettings` read from the current directory). The `goal` gate also receives the telemetry sink for advisor proposals as an extra argument.

The `cli` modules of five gates (`oo`, `coupling`, `suppressions`, `layers` and `goal`) build a `GateCommand` (`src/oo_ratchet/gate_command.py`); `design` does not. It parses the gate's flags (`GateOptions` and `GateSpec` in `gate_options.py`), picks the gate's mode, runs the gate and prints the report lines. Before it picks the mode, an action that judges or writes is held to the repository: `Containment.require` (`core/adapters/containment.py`) refuses a source or named file that leads outside it; see [Source selection](source-selection.md). A `StateError` raised while a gate runs becomes a `FAIL:` line and exit code 1, never a traceback. A mode error or a boundary error, which includes that refusal, exits 2, and an incomplete scan that reaches the `Dispatcher` also exits 2. When a project sets a gate's mode to `advise`, a measured failure from `--check` exits 0.

Standard output carries only gate reports and `--json` output. Diagnostics go to a log file under the home directory, and warnings and errors also go to standard error.

## The per-gate subpackages

Each gate is a subpackage under `src/oo_ratchet/`: `oo`, `coupling`, `suppression`, `design`, `layers` and `goal`. They share a recurring shape. A `cli.py` parses arguments. A scorer, scanner or metrics module measures the tree. A baseline module reads and writes the JSON snapshot, and a `gitio` module reads the base commit's blobs through git. A ratchet or compare module decides the verdict. Writer, bless and relax modules perform the audited write operations, an audit module appends to the `.jsonl` log, and outcome and report modules render the result.

The source files are chosen the same way for every gate; see [Source selection](source-selection.md).

## The core package

`src/oo_ratchet/core/` holds the shared contract of the gates, split into three subpackages:

- `core/domain`: pure types and rules such as gaps, causes, ranking, metrics, verdicts, layer tables, plan limits and goal specifications.
- `core/application`: operations over ports, such as the gate policy, update operations, goal checks, the advisor's survey and planner, and the port definitions themselves.
- `core/adapters`: implementations of those ports, such as the git repository reader, JSON stores, the OpenAI text adapter and the views that print results.

## The four rings the package enforces on itself

The package declares a `[tool.oo-ratchet.layers]` table in `pyproject.toml` and checks itself with the `layers` gate and the `design` check. The fixed four-ring form names `entry`, `adapters`, `application` and `domain`. Each ring is a list of module name patterns:

- `entry` holds the package root, `__main__`, `gates`, `commands`, logging, usage and telemetry settings, every `*.cli` module, `gate_command`, `gate_options`, `design.output`, and a few goal modules (`goal`, `goal.summaryrun`, `goal.proposerun`).
- `adapters` holds modules by role name across packages (`*.gitio`, `*.baseline`, `*.audit`, `*.report`, `*.outcome`, `*.persist`, `*.pyproject`, `*.config`, `*.tree`, `*.trees` and similar), the source-selection modules (`source_set`, `sources`, `source_history`, `source_archive`), several `goal` flow modules, `doctor.probes` (the one `doctor` module that reads the machine), and everything under `oo_ratchet.core.adapters`.
- `application` holds `oo_ratchet.core.application.*`, `backfill`, and role-named modules such as `*.ratchet`, `*.compare`, `*.bless`, `*.relax`, `*.writer`, `*.rescan`, `*.apply`, `*.scan` and the shadow scan and report modules.
- `domain` holds the core packages and the pure per-gate packages (`oo`, `coupling`, `design`, `layers`, `suppression`) and `doctor`. A module in a domain package that performs IO is reported by the `domain-io` design rule. A root-level module that appears in no row is unlayered.

The gate lets a ring import only what the fixed form allows; the `layers` gate keeps a baseline of forbidden import edges that may only shrink. Details are in [The layers gate](../gates/layers.md) and `docs/LAYERS.md`.

## Goal target for the package itself

`pyproject.toml` also declares `[tool.oo-ratchet.goal.*]` tables for every check. Only the `layers` check is enforced. The `design`, `oo`, `coupling` and `suppressions` tables set `mode = "advise"` and `design-advisory` sets no mode. Every allowance is 0 gaps, so every check is met only with no gaps at all. A `[tool.oo-ratchet.goal.suppressions.accept]` table names the per-file ignores the package keeps on purpose (`S101` and `S603` in `tests/*`, `S603` in `core/adapters/gitprocess.py`); those pairs are not counted as gaps. See [Goal mode](../goal/goal-mode.md).
