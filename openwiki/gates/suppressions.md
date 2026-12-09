---
type: "Reference"
title: "The suppressions gate"
description: "The regression-only gate on the total count of linter and type-checker suppressions: what is counted, how files are scanned, and the audited writes."
tags: [suppressions, ratchet, gate]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-09T00:02:52.850Z
sources:
  - id: openwiki-source-a07ffcd730be257a809b03b3
    resource: repo://docs/REFERENCE.md
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
  - id: openwiki-source-7e3c7fed6d8378410b7cbb4e
    resource: repo://src/oo_ratchet/core/adapters/statefiles.py
  - id: openwiki-source-b397a73987c1fed367b03c0a
    resource: repo://src/oo_ratchet/core/adapters/tallystate.py
  - id: openwiki-source-e9ec71ef6555bba8611ce62f
    resource: repo://src/oo_ratchet/goal/suppressed.py
  - id: openwiki-source-0b54f50bddcb9f3ae1092ac5
    resource: repo://src/oo_ratchet/suppression/cli.py
  - id: openwiki-source-fd21b2349f1600604d4e15ce
    resource: repo://src/oo_ratchet/suppression/patterns.py
  - id: openwiki-source-9b024fc794d075fc27b8a2f3
    resource: repo://src/oo_ratchet/suppression/pyproject.py
generated: { by: "claude-code", at: "2026-12-08T22:36:00.915Z" }
---

# The suppressions gate

`oo-ratchet suppressions <verb> [SRC ...]` counts the comments and configuration entries that switch off a linter or type checker, and fails if the total rose compared with a fresh scan of the base tree. It is regression-only and has no fixed numeric cap: the allowed total is the live base-tree total plus any active audited waivers.

Related pages: [The noun-verb command tree](../architecture/command-tree.md), [State files, CI and release](../workflow/state-files-and-release.md). The full specification is `docs/REFERENCE.md`.

## What is counted

`FileSuppressions` (`suppression/patterns.py`) counts these categories per file:

| Category | Matches |
| --- | --- |
| `noqa` | `# noqa` on a code line |
| `type_ignore` | `# type: ignore` on a code line |
| `pylint_disable` | `# pylint: disable` on a code line |
| `pyright_ignore` | `# pyright: ignore` on a code line |
| `file_level` | File-wide directives: `# ruff: noqa`, `# flake8: noqa`, `# mypy: ignore-errors`, `# pyright: basic`, `# pylint: skip-file`, `# pyright: report... = false`; an own-line `# pylint: disable`; and a `# type: ignore` placed before the first code line |
| `per_file_ignores` | Entries of Ruff's `[tool.ruff.lint.per-file-ignores]`, counting each listed code for each literal pattern rather than each matching file |

The full list of categories is `CATEGORIES` in `patterns.py`: the five comment patterns plus `per_file_ignores`.

## How the scan works

The scanner uses Python's `tokenize` module, not a regular expression over the text, so a `# noqa` inside a string literal does not count. A line counts as code when it carries any token other than newline, indentation, comment or end markers; each line spanned by a string or other token is marked as code. An inline marker counts once per matching category on a code line, not once per rule code. File-level directives count wherever they appear.

When a file cannot be tokenized (`tokenize.TokenError`, `SyntaxError` or `IndentationError`) the scan falls back to counting every line that contains a marker, with no code-line check. This deliberately over-counts, so a broken file can only raise or hold the total. The reason in the source: the base side is never re-tokenized, so counting zero would let a pull request that added suppressions and broke tokenization read as a decrease.

`SuppressionCensus` (`suppression/census.py`) builds one `FileSuppressions` per named source text, in the order given, from texts that have already been read. The pyproject reader (`suppression/pyproject.py`) supplies the per-file-ignores count.

## Verbs

`suppression/cli.py` declares the `suppressions` noun; each verb runs through `GateCommand` (see [The noun-verb command tree](../architecture/command-tree.md)).

| Verb | Does | Options |
| --- | --- | --- |
| `show` | Prints the suppression counts; `--per-file` adds a per-file table, `--json` the gate's own JSON counts. Writes nothing; exit 0. | `--per-file` |
| `check` | Compares the total with a scan of the base; exit 1 if it rose. | `--base-ref REF`, `--require-base`, `--tripwire` |
| `update` | Records the counts in the baseline, never loosening it. | `--allow-ci-write` |
| `rebaseline` | Resets the baseline to the current counts, audited; it may rise. | `--reason TEXT` (required), `--allow-ci-write`, `--source REF` |
| `relax` | Waives one file's rise for this change, justified and audited. | `--file PATH`, `--justify TEXT`, `--base-ref`, `--allow-ci-write` |
| `log` | Prints the audit history; scans nothing (`SuppressionLog`). | |

`SuppressionRun` scans the target with `Scanner`, anchoring the scan and the state files to the repository root so that running from a subdirectory reads the right `pyproject.toml` and baseline. A corrupt baseline or ledger, or a pyproject error, raises `NoVerdictError`: a `FAIL:` line and exit 1. A Python file that cannot be read leaves the scan incomplete, which exits 2. Judging and writing verbs refuse sources and named files outside the repository (see [Source selection](../architecture/source-selection.md)).

The gate itself is `TallyGate` (`core/adapters/tallygate.py`), shared with the tally operations in the core package. It runs with these three state files in `.punt-labs/oo-ratchet/`, not the repository root:

- `suppression-baseline.json`, the snapshot of counts.
- `suppression-audit.jsonl`, the append-only audit log.
- `suppression-relax.json`, the per-file waivers.

`TallyGate.suppressions()` opens them through `TallyState` (`core/adapters/tallystate.py`), which first moves any legacy root file (`.suppression-baseline.json`, `.suppression-audit.jsonl`, `.suppression-relax.json`) into the directory.

## Check and write operations

- `suppressions check` compares the current total with a scan of the base tree. Adding a suppression fails the gate unless the same change removes another.
- `suppressions update` refuses a static-total increase.
- `suppressions rebaseline --reason TEXT` is an audited reset to the current counts. It can raise the snapshot but does not waive a live base-tree increase.
- `suppressions relax --file FILE --justify TEXT` records a per-file ceiling in `.punt-labs/oo-ratchet/suppression-relax.json`. Only the current change can use it, and growth beyond the ceiling is not covered.
- All writes refuse under `GITHUB_ACTIONS=true` unless `--allow-ci-write` is passed.
- `--tripwire` is the post-merge mode for pushes to `main`: an absent base baseline is treated as the one-time adoption merge.

On this repository, `make check-suppressions` compares the total against the base. The `suppressions` target in `[tool.oo-ratchet.goal]` allows 0 gaps in advise mode. `[tool.oo-ratchet.goal.suppressions.accept]` names the per-file ignores the repository keeps on purpose, as `pattern = [rules]`: here `S101` and `S603` in `tests/*` and `S603` in `src/oo_ratchet/core/adapters/gitprocess.py`. An accepted pair stops counting as a goal gap and as an advisor fix, but the gate still counts it, and its baseline and audit format are unchanged. Only pairs that `[tool.ruff.lint.per-file-ignores]` actually declares can be accepted, and `goal show --base-ref` warns when `accept` gains a pair. See [Goal mode](../goal/goal-mode.md).
