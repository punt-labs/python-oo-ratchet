---
type: "Reference"
title: "The coupling gate"
description: "The coupling and cohesion regression gate: its five metrics, targets and caps, command line and state files."
tags: [coupling, cohesion, gate]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-08T22:36:00.915Z
sources:
  - id: openwiki-source-dd75b770c7ea143216b64d94
    resource: repo://src/oo_ratchet/cli_options.py
  - id: openwiki-source-fa036f0db296c978c472e073
    resource: repo://src/oo_ratchet/cli_verbs.py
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
generated: { by: "claude-code", at: "2026-12-08T22:36:00.915Z" }
---

# The coupling gate

`oo-ratchet coupling <verb> [SRC ...]` scores each module's coupling and cohesion and compares the result with a committed baseline. It is regression-only: a file may not get worse than its baseline row, but nothing has to improve (the OO gate has that rule; see [Architecture overview](../architecture/overview.md) for how the gates relate).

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

`ModuleCouplingMetrics` in `coupling/metrics.py` assembles the per-module values from a parsed syntax tree; the public-name count and the LCOM computation (exemptions, field-access rules, pair counting) are module functions in the same file. LCOM (lack of cohesion of methods) is the fraction of instance-method pairs that share no `self` field, rounded to three places. A class needs at least two instance methods to get a score. Static and class methods are skipped. Only top-level classes count.

Which `self.X` uses count as a shared field:

- Every read or write of `self.X`, public or private.
- A call `self.X(...)` is method dispatch and does not count, unless `X` is a field the class *stores*. Then the call is a use of that field: a class whose `__new__` stores an injected callable in `self._run` and whose `run()` calls `self._run(...)` shares `_run` between the two methods.
- A stored field (`_stored_fields`) is a name assigned on `self` in any method, or bound to data in the class body (read in order, `__slots__` included), minus every name that ends up bound to a method. A class-body name bound to a `def`, an alias of one (`execute = run`), a base class's method (`Base.run`), a known method wrapper (`staticmethod`, `property`, `cached_property`, `partialmethod` ...) or a call taking a method as an argument is a method. `functools.partial(f, ...)` builds a plain callable object, so it is data.
- Stores inside a nested class, or a nested function or lambda with its own `self` parameter, belong to another receiver and are not the method's own. A bare annotation `self.x: T` stores nothing.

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
- `coupling show` exits 1 when any aggregated metric fails.

## Verbs

`coupling/cli.py` declares the `coupling` noun; every verb runs `CouplingRun` through `GateCommand` (see [The noun-verb command tree](../architecture/command-tree.md)).

| Verb | Does | Options |
| --- | --- | --- |
| `show` | Prints the score table and the per-package table (`--per-file` adds the per-file table; `--json` the gate's own JSON view). Writes nothing. | `--per-file` |
| `check` | Compares touched files with the base; exit 1 if a metric regressed. | `--base-ref REF`, `--require-base`, `--tripwire` |
| `update` | Records the touched files' scores in the baseline after a passing check. | `--base-ref`, `--require-base`, `--allow-ci-write`, `--source REF` |
| `rebaseline` | Resets the baseline, audited: the whole tree, or only each `--file`. `--base-ref` names the commit whose caps it reads. | `--reason TEXT` (required), `--file PATH` (repeatable), `--base-ref`, `--require-base`, `--allow-ci-write`, `--source` |
| `relax` | Records a justified waiver for one file's scores, audited. `--base-ref` names the commit whose caps it compares with. | `--file PATH`, `--justify TEXT`, `--base-ref`, `--allow-ci-write`, `--source` |
| `log` | Prints the audit history. | |

Behaviour worth knowing:

- `rebaseline` refuses a blank `--reason` as an input error (exit 2).
- A judging or writing verb refuses sources and named files outside the repository; see [Source selection](../architecture/source-selection.md).
- `show` exits 2 when a module did not parse, so an incomplete scan never reads as a pass.
- A missing source is an input error (`Not found: <src>`, exit 2). An unreadable file, an unreadable coupling configuration or a corrupt in-tree baseline raises `NoVerdictError`: a `FAIL:` line and exit 1, not a traceback.
- `--tripwire` is the post-merge mode for pushes to `main`: an absent base baseline is treated as the one-time adoption merge and passes.
- `check` and `update` name the ref when `--base-ref REF` does not resolve (`cannot resolve --base-ref REF ...`).

## State files

The gate keeps its state in the directory `.punt-labs/oo-ratchet/`, never the repository root: `coupling-baseline.json`, a JSON object keyed by repository-relative POSIX path whose rows hold the five metrics, and `coupling-audit.jsonl`, an append-only log with one JSON object per audited operation. `coupling/cli.py` builds the gate with `MetricGate.coupling()`, which opens the files through `MetricState` (`core/adapters/metricstate.py`); the shared `MetricGate` (in `core/adapters/metricgate.py`) runs the check, update, relax, bless and rebaseline operations. Building the state first moves any legacy root file (`.oo-coupling-baseline.json`, `.oo-coupling-audit.jsonl`) into the directory. See [State files, CI and release](../workflow/state-files-and-release.md) for the formats, the move and the audited loosening operations.

Scoped `update` also backfills missing rows for parse-clean files outside the diff, and drops the row of any file that no longer exists.
