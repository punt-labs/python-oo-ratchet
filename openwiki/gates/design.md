---
type: "Reference"
title: "The design check"
description: "The advisory design scanner: its rules, gate-capable subset, merge-base comparison and seeded evals."
tags: [design, advisory, evals]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-08T22:36:00.915Z
sources:
  - id: openwiki-source-f07520170d3d4915ae762528
    resource: repo://docs/DESIGN.md
  - id: openwiki-source-84bf3a90df54b1f0a96eb540
    resource: repo://evals/design/README.md
  - id: openwiki-source-e398498e72af5e6ad2608626
    resource: repo://src/oo_ratchet/core/domain/findings.py
  - id: openwiki-source-1d4ae46cb9187d3963c05ee1
    resource: repo://src/oo_ratchet/design/cli.py
  - id: openwiki-source-708ad9324848a34c46dcde20
    resource: repo://src/oo_ratchet/design/enforcement/output.py
  - id: openwiki-source-5a8c77825fa4f8c4ccba1073
    resource: repo://src/oo_ratchet/design/shadow_keys.py
  - id: openwiki-source-d8752e1f21447caba2d81bd1
    resource: repo://tests/design/test_design_evals.py
generated: { by: "claude-code", at: "2026-12-08T22:36:00.915Z" }
---

# The design check

`oo-ratchet design <verb> [SRC ...]` is the advisory scanner. It reports object-oriented design smells that the metric gates cannot see, and against a base it reports only what a change adds or removes. It has no baseline file.

Related pages: [The layers gate](layers.md), [Goal mode](../goal/goal-mode.md), [The noun-verb command tree](../architecture/command-tree.md). The full rule reference is `docs/DESIGN.md` in the repository.

## Verbs

`design/cli.py` declares the `design` noun. Its three verbs share `DesignVerb`, which hands the source, `--layers` and `--base-ref` to `DesignOutput`; unlike the other gates, design does not run through `GateCommand`.

| Verb | Does | Options |
| --- | --- | --- |
| `list` | Prints every finding; exit 0. | `--layers FILE` |
| `diff` | Prints the findings the change adds and removes since the merge base of `REF` and `HEAD`, and the per-file metric deltas; exit 0. | `--base-ref REF` (required), `--layers FILE` |
| `check` | As `diff`, but exits 1 when the change adds a finding of a gate-capable rule. | `--base-ref REF` (required), `--layers FILE` |

`--layers FILE` is a TOML layer table used instead of the one found in `pyproject.toml`. `--json` prints the report's JSON document.

## Exit codes

- `list` and `diff` exit 0 on findings.
- Invalid paths, refs or layer configuration, and unreadable Python, exit 2, so an incomplete scan is never presented as an improvement. With a base, a parse error also exits 2; `list` lists a module that does not parse under `skipped (unparseable)` and exits 0.
- `check` exits 1 when the change adds a finding of a gate-capable rule, after the report is printed, and names the blocking keys on stderr: `oo-ratchet design check: N added gate-capable finding(s): (rule, module, symbol), ...`.

`DesignRun` (`design/enforcement/output.py`) scans once and renders the text and JSON report. For `check` it reads the added keys from the `tier0` and `tier1` lists of the JSON report and keeps those whose rule is in `Rules.GATE_CAPABLE`; any that remain make the run return 1. Asked to enforce without a ref, it raises `design check needs --base-ref`.

## The rules

`Rules` in `core/domain/findings.py` lists the seventeen rules in report order: `stateless-single-method`, `stateless-function-bag`, `getter-heavy`, `concrete-cross-package-import`, `layer-import`, `domain-io`, `unlayered-module`, `thick-entry`, `envied-data`, `feature-envy`, `data-clump`, `misplaced-function`, `primitive-params`, `tag-switch`, `middle-man`, `split-cohesion` and `size-cap`.

Rule modules under `src/oo_ratchet/design/` emit them: class and shape rules (`class_rules.py`, `class_shape_rules.py`, `shape_rules.py`), data-placement rules (`envy_rules.py`, `data_rules.py`, `clump_rules.py`, `misplaced_rule.py`), `middle_man.py`, `tag_switch.py`, `signature_rules.py`, `size_rules.py` and the layer rules (`layers.py` and the `layer_*` modules in `core/domain`). They all work over a syntactic index of the project's classes (`project_types`, receiver binding and type modules); the checks are syntactic, not type or flow analysis. A receiver is typed only by a parameter annotation, a local annotation or a direct assignment from a project class constructor.

Layer rules need a `[tool.oo-ratchet.layers]` table, read from the nearest `pyproject.toml` above the scanned package or from `--layers`. With no table there are no layer findings. Data-placement checks run without layer configuration. With the fixed four-ring table, `stateless-single-method` and `stateless-function-bag` are not reported for classes in `adapters` or `entry` modules, and `concrete-cross-package-import` is not reported for entry modules or for imports of a strictly inner ring.

## Gate-capable rules

Only five rules can make `design check` fail: `layer-import`, `unlayered-module`, `thick-entry`, `size-cap` and `stateless-single-method`. They are the rules measured right at least 90% of the time on four adopter repositories, per `docs/architecture/b4-design-precision.md`. Every other rule is advisory and cannot fail a build.

## `diff` and `check`: comparing with the merge base

`--base-ref REF` scans the source at the git merge base of `REF` and `HEAD` in an isolated, detached temporary worktree that is removed afterwards, then scans the working tree, including uncommitted Python files. Without `--layers`, each tree discovers its own layer configuration; an explicit override applies to both scans. No baseline file or waiver is read.

Findings become `DesignKey` values of `(rule, module, symbol)` (`design/shadow_keys.py`). Line numbers and detail text do not take part. `KeyChanges` compares the base and current keys as multisets with `collections.Counter`, so an increase in the count of an existing key still counts as added debt. Added and removed keys are sorted. Modules are dotted names rooted at the scanned package, so a rename appears as one removed and one added key.

Keys fall into tiers: tier 0 holds `size-cap`, `layer-import` and `domain-io` (`Rules.TIER0`); every other rule is tier 1. The report's verdict, in order:

1. Any added tier 0 key: `would-fail: tier0`.
2. Any added tier 1 key: `would-fail: tier1`.
3. Otherwise any removed tier 1 key: `good-deed: trade` (tier 2 regressions are accepted in that trade).
4. Otherwise any tier 2 per-file OO metric regression: `would-fail: tier2`.
5. A tier 2 improvement with no regression: `good-deed`; else `neutral`.

Text and JSON output have deterministic ordering. Goal mode reuses this tiering; see [Goal mode](../goal/goal-mode.md).

## Design evals

`evals/design/` holds one directory per seeded case; the test's catalogue lists fourteen. Each has paired `bad/loans` and `good/loans` packages, a shared `behavior.py` and an `expected.toml` of `(rule, path, symbol)` keys. Some cases add a `layers.toml`. `tests/design/test_design_evals.py` checks recall, precision and ordering. A known false positive stays a strict `xfail`; a fixture is not edited to hide it. `make type` runs mypy once per variant because every variant uses the package name `loans`.
