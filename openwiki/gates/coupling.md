---
type: "Reference"
title: "The coupling gate"
description: "The coupling and cohesion regression gate: its five metrics, targets and caps, command line and state files."
tags: [coupling, cohesion, gate]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-07T07:56:11.515Z
sources:
  - id: openwiki-source-ecf9b709dbdaadf6a8af9608
    resource: repo://src/oo_ratchet/core/adapters/metricgate.py
  - id: openwiki-source-7e3c7fed6d8378410b7cbb4e
    resource: repo://src/oo_ratchet/core/adapters/statefiles.py
  - id: openwiki-source-f83ed2bb9f723e3c46d3a546
    resource: repo://src/oo_ratchet/coupling/cli.py
  - id: openwiki-source-2772980cd27f7ec6073ce10a
    resource: repo://src/oo_ratchet/coupling/metrics.py
  - id: openwiki-source-f2ab282288dc6c3bc073bbc7
    resource: repo://src/oo_ratchet/coupling/scorer.py
  - id: openwiki-source-df67352cf13688d05b8b278f
    resource: repo://src/oo_ratchet/coupling/thresholds.py
  - id: openwiki-source-d38b1baae12d5afd28492e79
    resource: repo://src/oo_ratchet/gate_options.py
generated: { by: "claude-code", at: "2026-12-07T07:56:11.515Z" }
---

# The coupling gate

`oo-ratchet coupling <src>` scores each module's coupling and cohesion and compares the result with a committed baseline. It is regression-only: a file may not get worse than its baseline row, but nothing has to improve (the OO gate has that rule; see [Architecture overview](../architecture/overview.md) for how the gates relate).

Related pages: [Architecture overview](../architecture/overview.md), [State files, CI and release](../workflow/state-files-and-release.md).

## What is measured

Five metrics are scored per file. Their targets live in `src/oo_ratchet/coupling/thresholds.py` as `COUPLING_METRICS`:

| Metric | Target | How it is computed |
| --- | --- | --- |
| `efferent_coupling` | `<= 10` | The number of distinct internal modules resolved from a module's top-level imports. |
| `public_names` | `<= 15` | The length of a literal list or tuple `__all__` when the module has one; otherwise the count of public top-level classes, functions and simple assignment targets (names not starting with an underscore). |
| `circular_imports` | `== 0` | Filled in by the scorer once the whole-package import graph is known, because one module cannot see a cycle it only takes part in. |
| `max_lcom` | `<= 0.8` | The highest LCOM among the module's eligible classes, or 0 when there are none. |
| `avg_lcom` | `<= 0.5` | The mean LCOM among eligible classes, rounded to three places, or 0 when there are none. |

`ModuleCouplingMetrics` in `coupling/metrics.py` assembles the per-module values from a parsed syntax tree; the public-name count and the LCOM computation (exemptions, field-access rules, pair counting) are module functions in the same file. LCOM (lack of cohesion of methods) is the fraction of instance-method pairs that share no `self` data attribute, rounded to three places. A class needs at least two instance methods to get a score. Static and class methods are skipped, and a `self.helper()` call is not counted as shared state. Only top-level classes count.

A class is exempt from LCOM when it is a `Protocol`, `TypedDict` or `BaseModel` definition, or when it is a value shape (a `@dataclass`, or a class with an empty `__slots__`) that stores no instance state. The `stateless-values` setting, when set to `any`, also exempts every class that stores no private `self._*` state.

Imports inside functions, classes or conditional blocks, external dependencies and dynamic imports are not coupling edges.

## Targets, relaxation and caps

`CouplingTargets` decides which target a file is judged by:

- Paths ending in `__main__.py` get relaxed targets: `public_names <= 100` and `efferent_coupling <= 15`.
- A per-path cap from the coupling configuration (`caps`, read by `CouplingConfig`) overrides the target for that exact repository-relative path only. A cap on an `==` metric such as `circular_imports` becomes a `<=` comparison.
- `efferent_coupling` is a ceiling: a file's import count may rise up to its target without being a regression. Which direction an import points is the layers gate's job.
- A comparison honours a cap only as far as the comparison base's `pyproject.toml` grants it, so a change cannot raise its own limit.

## How summary grades are decided

`CouplingScorer` (`coupling/scorer.py`) receives rows that were already scored, so it does no file IO. It summarises them and grades each aggregated metric `PASS` or `FAIL`:

- `efferent_coupling`, `public_names`, `circular_imports` and `max_lcom` aggregate as the worst value across files (`MAX_AGGREGATED`). They pass only if every file meets its own target, including the `__main__` relaxation and any cap.
- `avg_lcom` is averaged, and its mean over the uncapped files is compared with the strict target.
- Files that fail to parse are excluded from scoring and reported separately.
- A run without `--check` exits 1 when any aggregated metric fails.

## Command line

The coupling `SPEC` in `coupling/cli.py` defines exactly one action per run; two actions are an argparse error. The actions are `--check`, `--update`, `--rebaseline`, `--threshold`, `--relax FILE`, `--rebaseline-files PATH[,PATH...]`, `--log` and `--json`. The modifiers are `--justify`, `--reason`, `--base-ref REF`, `--require-base`, `--allow-ci-write`, `--source REF` and `--tripwire`.

Behaviour worth knowing:

- `--rebaseline-files` needs at least one path and a non-blank `--reason`; otherwise the command line is rejected as a usage error.
- A judging or writing action refuses sources and named files outside the repository; see [Source selection](../architecture/source-selection.md).
- A view exits 2 when a module did not parse, so an incomplete scan never reads as a pass.
- A missing source path, an unreadable file or a corrupt in-tree baseline produces a `FAIL:` line and exit code 1, not a traceback.
- `--tripwire` is the post-merge mode for pushes to `main`: an absent base baseline is treated as the one-time adoption merge and passes.
- Without `--check`, `--update` or another write action, the command prints a table (or JSON with `--json`), a per-package table, and, with `--threshold`, a per-file table.

## State files

The gate keeps its state in the directory `.punt-labs/oo-ratchet/`, never the repository root: `coupling-baseline.json`, a JSON object keyed by repository-relative POSIX path whose rows hold the five metrics, and `coupling-audit.jsonl`, an append-only log with one JSON object per audited operation. `coupling/cli.py` builds the gate with `MetricGate.coupling()`, which opens the files through `MetricState` (`core/adapters/metricstate.py`); the shared `MetricGate` (in `core/adapters/metricgate.py`) runs the check, update, relax, bless and rebaseline operations. Building the state first moves any legacy root file (`.oo-coupling-baseline.json`, `.oo-coupling-audit.jsonl`) into the directory. See [State files, CI and release](../workflow/state-files-and-release.md) for the formats, the move and the audited loosening operations.

Scoped `--update` also backfills missing rows for parse-clean files outside the diff, and drops the row of any file that no longer exists.
