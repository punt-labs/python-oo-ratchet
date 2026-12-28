---
type: "Reference"
title: "The coupling gate"
description: "The coupling and cohesion regression gate: its five metrics, targets and caps, command line and state files."
tags: [coupling, cohesion, gate]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T21:56:10.703Z
sources:
  - id: openwiki-source-fa036f0db296c978c472e073
    resource: repo://src/oo_ratchet/cli_verbs.py
  - id: openwiki-source-ecf9b709dbdaadf6a8af9608
    resource: repo://src/oo_ratchet/core/adapters/metricgate.py
  - id: openwiki-source-dc34946de6b3185845e1189f
    resource: repo://src/oo_ratchet/core/application/baserecord.py
  - id: openwiki-source-9d3f1f643d25a44271e4cd2a
    resource: repo://src/oo_ratchet/coupling/class_body.py
  - id: openwiki-source-f83ed2bb9f723e3c46d3a546
    resource: repo://src/oo_ratchet/coupling/cli.py
  - id: openwiki-source-ef58fd0eda6255bc51336795
    resource: repo://src/oo_ratchet/coupling/filekinds.py
  - id: openwiki-source-2772980cd27f7ec6073ce10a
    resource: repo://src/oo_ratchet/coupling/metrics.py
  - id: openwiki-source-f2ab282288dc6c3bc073bbc7
    resource: repo://src/oo_ratchet/coupling/scorer.py
  - id: openwiki-source-df67352cf13688d05b8b278f
    resource: repo://src/oo_ratchet/coupling/thresholds.py
generated: { by: "claude-code", at: "2026-12-28T21:56:10.703Z" }
---

# The coupling gate

`oo-ratchet coupling <verb> [SRC ...]` scores each module's coupling and cohesion and compares the result with a committed baseline. It is regression-only: a file may not get worse than its baseline row, but nothing has to improve (the OO gate has that rule; see [The oo gate](oo.md)).

Related pages: [Architecture overview](../architecture/overview.md), [Source selection](../architecture/source-selection.md), [State files, CI and release](../workflow/state-files-and-release.md).

## What is measured

Five metrics are scored per file. Their targets live in `src/oo_ratchet/coupling/thresholds.py` as `COUPLING_METRICS`:

| Metric | Target | How it is computed |
| --- | --- | --- |
| `efferent_coupling` | `<= 10`, ceiling | The number of distinct internal modules resolved from a module's top-level imports. |
| `public_names` | `<= 15`, ceiling | The length of a literal list or tuple `__all__` when the module has one; otherwise the count of public top-level classes, functions and simple assignment targets. |
| `circular_imports` | `== 0` | 1 for a module in an internal import cycle, filled in once the whole-package import graph is known. |
| `max_lcom` | `<= 0.8`, ceiling | The highest LCOM among the module's eligible classes, or 0 when there are none. |
| `avg_lcom` | `<= 0.8`, ceiling | The mean LCOM among eligible classes, rounded to three places, or 0 when there are none. |

`avg_lcom` has the target of `max_lcom`. A file's average is never above its worst class, so the average fails no file whose classes each meet the class limit; a lower target for the average failed a file's only class at a score the class limit allows.

A ceiling metric may move either way at or under its limit: a rise is not a regression and a fall is not an improvement. Over the limit, any rise regresses and any fall improves. `circular_imports` is compared value by value. The reasons are in the module docstring of `thresholds.py`: a correct layering fix usually adds an import, a new public function belongs in the module it fits, and splitting a class that already meets its target earns nothing.

`module_coupling_metrics` in `coupling/metrics.py` assembles the per-module values from a parsed syntax tree. LCOM (lack of cohesion of methods) is the fraction of instance-method pairs that share no `self` field, rounded to three places. A class needs at least two instance methods to get a score. Static and class methods are skipped. Only top-level classes count.

Which uses count as a shared field (the full rules are in `docs/REFERENCE.md`, "Targets and Counting Rules"):

- Every read or write of `self.X`, public or private, anywhere in the method body.
- A call `self.X(...)` is method dispatch and does not count, unless `X` is a field the class *stores* (assigned on `self` in some method, or bound to data in the class body, `__slots__` included). A class-body name bound to a `def`, an alias of one, a base class's method or a known method wrapper is a method, not data; `functools.partial(f, ...)` is data.
- A method also uses the fields of every method of the same class it reaches through `self.X`, by a call or a property read, however many calls deep. A public method that names no field and works through private helpers uses the helpers' fields. Inherited methods, static methods and class methods are not followed.
- A field that holds a *bundle* is read as the bundle's fields (`coupling/bundles.py`). A bundle is a private, top-level, method-free class of the same module. `self.F.x` is a use of the one field `F.x`; any other use of `self.F` uses every field of the bundle. The score is then the same whether the fields sit on the class or in the bundle.
- Stores inside a nested class, or a nested function or lambda with its own `self` parameter, belong to another receiver.

A class is exempt from LCOM when it is a `Protocol`, `TypedDict` or `BaseModel` definition, an enum whose body names no attribute of `self`, or a value shape (a `@dataclass`, or a class with an empty `__slots__`) that stores no instance state. The `stateless-values` setting, when set to `any`, also exempts every class that stores no private `self._*` state.

Imports inside functions, classes or conditional blocks, external dependencies and dynamic imports are not coupling edges.

## Targets, file kinds and caps

`CouplingTargets` decides which limit a file is judged by:

| Kind of file | `efferent_coupling` | `public_names` |
| --- | --- | --- |
| `__main__.py` | `<= 20` | `<= 100` |
| A module in the `entry` ring of the fixed four-ring layers table (`WIRING`) | `<= 20` | `<= 15` |
| A package `__init__.py` that only lists names (`LISTING`) | `<= 100` | `<= 100` |

- `coupling/filekinds.py` reads a file's kind from the working tree. An `__init__.py` only lists names when its body holds nothing but a docstring, imports, assignments to `__all__` and `if TYPE_CHECKING:` blocks of imports. A listing in the entry ring gets the listing's limits.
- A per-path cap from the coupling configuration (`caps`, read by `CouplingConfig`) overrides the target for that exact repository-relative path only. A cap on `circular_imports` becomes a `<=` comparison.
- A comparison honours a cap only as far as the comparison base's `pyproject.toml` grants it, so a change cannot raise its own limit. A cap tighter than the default that is on the base still binds a change that deletes it.

## A file with no baseline row at the base

`check`, `update`, `relax` and `rebaseline --file` compare a touched file with the base's baseline row. When the base baseline has no row for it (no row, an empty baseline `{}`, or a key spelled differently such as `./path`), `BaseRecord.base_row` (`core/application/baserecord.py`) decides:

- A file the base tree has is never new. Its scores at the base commit stand in for the row, measured by scoring a scratch checkout of that commit (`BaseScores`; see [Source selection](../architecture/source-selection.md)). A file that got worse then fails `check` as `REGRESSED`.
- A file is new when the branch added it, when the base has no baseline at all, or when its content at the base cannot be scored. A new file is reported as `NEW` information and is written with its current scores.
- A baseline row that lacks one metric (written by an older version) is completed the same way: the missing metric takes the file's score at the base, or the target when the base tree does not have the file (`not in the base tree`).
- `update` does not refuse a file the branch added against a row an earlier `update` on the same branch wrote for it (`BaseRecord.adds`).

## How summary grades are decided

`CouplingScorer` (`coupling/scorer.py`) receives rows that were already scored, so it does no file IO. It grades each aggregated metric `PASS` or `FAIL`:

- `efferent_coupling`, `public_names`, `circular_imports` and `max_lcom` aggregate as the worst value across files (`MAX_AGGREGATED`). They pass only if every file meets its own limit, including its kind and any cap.
- `avg_lcom` is averaged: each file with a cap for it is judged by that cap, and the mean of the others by the default limit.
- Files that fail to parse are excluded from scoring and reported separately.
- `coupling show` exits 1 when any aggregated metric fails.

## Verbs

`coupling/cli.py` declares the `coupling` noun; every verb runs `CouplingRun` through `GateCommand` (see [The noun-verb command tree](../architecture/command-tree.md)).

| Verb | Does | Options |
| --- | --- | --- |
| `show` | Prints the score table and the per-package table (`--per-file` adds the per-file table; `--json` the gate's own JSON view). Writes nothing. | `--per-file` |
| `check` | Compares touched files with the base; exit 1 if a metric regressed. | `--base-ref REF`, `--require-base`, `--tripwire` |
| `update` | Records the touched files' scores in the baseline after a passing check; a file the branch added is written with its current scores. | `--base-ref`, `--require-base`, `--allow-ci-write`, `--source REF` |
| `rebaseline` | Resets the baseline, audited: the whole tree, or only each `--file`. `--base-ref` names the commit whose caps it reads. | `--reason TEXT` (required), `--file PATH` (repeatable), `--base-ref`, `--require-base`, `--allow-ci-write`, `--source` |
| `relax` | Records a justified waiver for one file's scores, audited. `--base-ref` names the commit whose caps it compares with. | `--file PATH`, `--justify TEXT`, `--base-ref`, `--allow-ci-write`, `--source` |
| `log` | Prints the audit history. | |

Behaviour worth knowing:

- `rebaseline` refuses a blank `--reason` as an input error (exit 2).
- A judging or writing verb refuses sources and named files outside the repository; see [Source selection](../architecture/source-selection.md).
- `show` exits 2 when a module did not parse, so an incomplete scan never reads as a pass. A module too deeply nested for Python to parse counts as one that did not parse.
- `rebaseline` without `--file` refuses a source that is part of a package (`nested-source`): an import count is a score of a module in its whole package.
- A missing source is an input error (`Not found: <src>`, exit 2). An unreadable file, an unreadable coupling configuration or a corrupt in-tree baseline raises `NoVerdictError`: a `FAIL:` line and exit 1, not a traceback.
- `--tripwire` is the post-merge mode for pushes to `main`: an absent base baseline is treated as the one-time adoption merge and passes.
- `check` and `update` name the ref when `--base-ref REF` does not resolve (`cannot resolve --base-ref REF ...`).

## State files

The gate keeps its state in the directory `.punt-labs/oo-ratchet/`, never the repository root: `coupling-baseline.json`, a JSON object keyed by repository-relative POSIX path whose rows hold the five metrics, and `coupling-audit.jsonl`, an append-only log with one JSON object per audited operation. `coupling/cli.py` builds the gate with `MetricGate.coupling()`, which opens the files through `MetricState` (`core/adapters/metricstate.py`); the shared `MetricGate` (in `core/adapters/metricgate.py`) runs the check, update, relax, bless and rebaseline operations. Building the state first moves any legacy root file (`.oo-coupling-baseline.json`, `.oo-coupling-audit.jsonl`) into the directory. See [State files, CI and release](../workflow/state-files-and-release.md) for the formats, the move and the audited loosening operations.

Scoped `update` also backfills missing rows for parse-clean files outside the diff, and drops the row of any file that no longer exists.
