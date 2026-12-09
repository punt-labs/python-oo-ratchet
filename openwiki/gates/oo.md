---
type: "Reference"
title: "The oo gate"
description: "The must-improve object-oriented quality gate: its eight targets, comparison policy, check rules and audited write operations."
tags: [oo, ratchet, gate]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-08T22:36:00.915Z
sources:
  - id: openwiki-source-a07ffcd730be257a809b03b3
    resource: repo://docs/REFERENCE.md
  - id: openwiki-source-dd75b770c7ea143216b64d94
    resource: repo://src/oo_ratchet/cli_options.py
  - id: openwiki-source-a27019daf622ed3cc665c8fd
    resource: repo://src/oo_ratchet/core/adapters/gatecli.py
  - id: openwiki-source-464f81a9e50721a575029d31
    resource: repo://src/oo_ratchet/core/adapters/gitrepo.py
  - id: openwiki-source-b8f69a6ddebefb86afb9a257
    resource: repo://src/oo_ratchet/core/adapters/oostate.py
  - id: openwiki-source-7e3c7fed6d8378410b7cbb4e
    resource: repo://src/oo_ratchet/core/adapters/statefiles.py
  - id: openwiki-source-95c417beac4e6975f427a7dd
    resource: repo://src/oo_ratchet/core/application/bases.py
  - id: openwiki-source-584be7b46cbff9f4351f45dc
    resource: repo://src/oo_ratchet/core/application/oowaive.py
  - id: openwiki-source-31fd14f70f558538e1daf200
    resource: repo://src/oo_ratchet/core/application/policy.py
  - id: openwiki-source-8209059b8d843fa2d2bf8422
    resource: repo://src/oo_ratchet/oo/cli.py
  - id: openwiki-source-a0331bf8ace673748c4cfaed
    resource: repo://src/oo_ratchet/oo/thresholds.py
generated: { by: "claude-code", at: "2026-12-08T22:36:00.915Z" }
---

# The oo gate

`oo-ratchet oo <verb> [SRC ...]` scores the object-oriented quality of every file and compares the scores with a committed baseline. It is the must-improve gate: no metric may regress on a touched file, and normally at least one must improve.

Related pages: [Architecture overview](../architecture/overview.md), [The noun-verb command tree](../architecture/command-tree.md), [State files, CI and release](../workflow/state-files-and-release.md). The full specification is `docs/REFERENCE.md`.

## The eight targets

The targets are fixed in `src/oo_ratchet/oo/thresholds.py` as `OO_METRICS` and are not configurable:

| Metric | Target | Computation |
| --- | --- | --- |
| `encapsulation_ratio` | `>= 1.0` | Private `self` attribute assignments over all such assignments; 1 when there are none. |
| `avg_params` | `<= 4.0`, ceiling | Mean parameter count over every `def` and `async def`. |
| `max_complexity` | `<= 10` | The highest cyclomatic complexity of any function; 0 when there are no functions. |
| `avg_complexity` | `<= 5.0`, ceiling | Mean cyclomatic complexity of functions. |
| `module_size` | `<= 400`, ceiling | Physical lines that carry code tokens, excluding docstrings. |
| `init_violations` | `== 0` | Explicit synchronous `__init__` methods on non-dataclass classes. |
| `public_attr_violations` | `== 0` | Assignments to `self` attributes whose names do not start with an underscore. |
| `future_annotations` | `== 1` | Presence of `from __future__ import annotations`. |

Parameter counts exclude `*args` and `**kwargs` and subtract a leading `self` or `cls`. Code-line counting is in `oo/code_lines.py`; it excludes blank lines, comment-only lines and docstrings. Module shape (classes per module, methods versus functions) is reported by `oo show --json` but is not gated.

## Ranking and ceiling metrics

A `Metric` ranks a value by badness, where lower is better: the value itself for `<=`, its negation for `>=`, and the distance to the target for `==`. A ceiling metric ranks by `max(value, target)`, so every value under the target ranks the same. For `module_size`, `avg_params` and `avg_complexity`, growth under the target is neither a regression nor an improvement, and shrinking is not an improvement either. Over the target, any rise regresses and any fall improves. The module docstring explains why: comparing module size file by file rewarded splitting cohesive code into many tiny modules, and comparing the averages punished deleting trivial functions.

## The comparison policy

`GatePolicy` (`core/application/policy.py`) is the only thing that differs between the shared gates. The oo gate builds one from `OO_METRICS.items` in `oo/cli.py`. Its flags:

- `must_improve`: a change must improve a metric on a touched file, unless a waiver applies or every touched file already meets every target with no regression.
- `absolute_targets`: a new file, and a metric missing from a base row, is judged by the metric's target.
- `lock_rows`: the in-tree baseline must equal the scores of every touched or rewritten file.
- `in_tree_only`, `detailed_refusals`, `targets` and `names_neutral` adjust update behaviour, refusal messages, per-file targets and what a bless audits.

## What `oo check` decides

`oo check` compares touched-file scores with the baseline committed at the merge base, never with an intermediate commit on the branch, follows renames, and rejects regressions. It normally requires at least one improvement across existing touched files. If all touched files are new, meeting their targets suffices. If every touched file already in the base meets all eight targets and nothing regressed, the improvement requirement is met and the gate prints `PASS: all touched files at target, no regressions`. One touched file off target on any metric restores the requirement. The in-tree baseline must equal the current scores for touched files, otherwise the check fails with `baseline out of date -- run make update-oo`. A baseline row keyed outside the repository (an absolute or `../` key) also fails the check, naming the rows; `oo update --base-ref REF` or `oo rebaseline --reason TEXT` drops them.

`--allow-no-improvement` waives only the improvement requirement. It does not waive regressions, parse failures or baseline integrity. CI passes it for `release/*` and `post-release/*` branches and for pushes to `main`.

## A base that does not resolve

`check` and `update` fail closed when they cannot find the comparison base, and name what they were given:

- `--base-ref REF` that does not resolve, with an in-tree baseline present: `FAIL: cannot resolve --base-ref REF with an in-tree baseline present`.
- `--base-ref REF` that does not resolve with `--require-base` set: `FAIL: cannot resolve --base-ref REF and --require-base is set`.
- No `--base-ref` and an unresolvable merge base with a baseline present: `cannot resolve merge-base (origin/main unfetched or stale) with an in-tree baseline present; fetch origin/main or pass --base-ref`.
- `--base-ref REF` given for a source outside any git repository: `--base-ref REF needs a git repository; PATH is not inside one`.

`Bases` (`core/application/bases.py`) builds these failures; `Bases.shown` quotes an empty or blank ref and escapes non-printable characters so the message always shows what was passed. The texts are in `GateCli.MESSAGES` (`core/adapters/gatecli.py`).

## Verbs

`oo/cli.py` declares the `oo` noun with `GateVerbs("oo", ...)`; each verb runs `OoGate` (`core/adapters/oogate.py`) through `GateCommand` (see [The noun-verb command tree](../architecture/command-tree.md)).

| Verb | Does | Options |
| --- | --- | --- |
| `show` | Prints the scores against the targets; writes nothing; exit 1 if a file misses a target. `--per-file` adds the per-file breakdown; `--json` prints the gate's own JSON view. | `--per-file` |
| `check` | Compares touched files with the base (above). | `--base-ref REF`, `--require-base`, `--tripwire`, `--allow-no-improvement` |
| `update` | Records the touched files' scores after a passing check. | `--base-ref`, `--require-base`, `--allow-ci-write`, `--source REF` |
| `reconcile` | Brings the baseline in line with the whole tree, never loosening a row. | `--allow-ci-write`, `--source` |
| `audit` | Exits 1 if a scored file is missing from the baseline. | |
| `rebaseline` | Resets the baseline, audited: the whole tree, or only each `--file`. | `--reason TEXT` (required), `--file PATH` (repeatable), `--allow-ci-write`, `--source` |
| `relax` | Records a justified waiver for one file's scores, audited. | `--file PATH`, `--justify TEXT`, `--allow-ci-write`, `--source` |
| `log` | Prints the audit history. | |

## Write operations

All writes refuse when `GITHUB_ACTIONS=true` unless `--allow-ci-write` is given. `--source` is audit metadata, not authorization.

| Verb | Effect |
| --- | --- |
| `update` | Scoped to the diff against the base. Carries rename history, removes rows of vanished files, writes new and non-regressing rows, and refuses any regression against the merge-base baseline (the in-tree baseline when the base has none). Missing rows for parse-clean files outside the diff are backfilled. |
| `reconcile` | An explicit whole-tree sweep that never loosens, with rename carry and deletion pruning. It refuses a source that leaves out a baselined file still on disk. |
| `relax --file FILE --justify TEXT` | Writes all current metrics for an already-baselined file even over target. It refuses a blank justification, an unscored or new file, or a file with no actual regression, and audits only the loosened metrics as waivers. |
| `rebaseline --file PATH [--file PATH ...] --reason TEXT` | A bounded bless of named files. A metric blocks its file only when it is both over its target and worse than its prior baseline. `OoRebaselineFiles` explains a refusal as `metric=value fails target (over cap and regressed)`. A blank `--file` is refused (`a blank path names no file`, exit 2). |
| `rebaseline --reason TEXT` | A reset of the whole source tree to the current snapshot. It can loosen and is audited, but does not itself grant a regression waiver. A blank reason is refused before anything runs (exit 2). It refuses a source that leaves out a baselined file still on disk. |

A write stops, writing nothing, when a module in the scan does not parse. Each write saves the file first (a temporary file, synced, renamed over it) and then appends its audit line; if the audit line cannot be written, the log is cut back and the previous file restored. Writes and checks also refuse sources and named files outside the repository; see [Source selection](../architecture/source-selection.md).

Relax and bless audit entries that are absent from the comparison base waive only their recorded file and metric pairs, and only while the current value is locked in the in-tree baseline. How the audit log is read, including lines written by hand, is on [State files, CI and release](../workflow/state-files-and-release.md).

## State files

State lives in `.punt-labs/oo-ratchet/`, not the repository root: `oo-baseline.json` (one row of the eight metrics per repository-relative path) and `oo-audit.jsonl` (one JSON object per audited operation). Building the gate's state (`OoState`, `core/adapters/oostate.py`) first moves any legacy root file (`.oo-baseline.json`, `.oo-audit.jsonl`) into that directory. See [State files, CI and release](../workflow/state-files-and-release.md).
