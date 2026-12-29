---
type: "Reference"
title: "The design check"
description: "The advisory design scanner: its rules, gate-capable subset, merge-base comparison and seeded evals."
tags: [design, advisory, evals]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T23:41:38.428Z
sources:
  - id: openwiki-source-f07520170d3d4915ae762528
    resource: repo://docs/DESIGN.md
  - id: openwiki-source-84bf3a90df54b1f0a96eb540
    resource: repo://evals/design/README.md
  - id: openwiki-source-75a3318521ebfda50fafdefc
    resource: repo://src/oo_ratchet/core/domain/cochangepolicy.py
  - id: openwiki-source-e398498e72af5e6ad2608626
    resource: repo://src/oo_ratchet/core/domain/findings.py
  - id: openwiki-source-1d4ae46cb9187d3963c05ee1
    resource: repo://src/oo_ratchet/design/cli.py
  - id: openwiki-source-708ad9324848a34c46dcde20
    resource: repo://src/oo_ratchet/design/enforcement/output.py
  - id: openwiki-source-5a8c77825fa4f8c4ccba1073
    resource: repo://src/oo_ratchet/design/shadow_keys.py
  - id: openwiki-source-46ef0683f2a867a2efcaa74e
    resource: repo://src/oo_ratchet/design/shotgun_surgery.py
  - id: openwiki-source-d3f14c074ac0d218d79cff32
    resource: repo://tests/design/test_check_help.py
  - id: openwiki-source-d8752e1f21447caba2d81bd1
    resource: repo://tests/design/test_design_evals.py
generated: { by: "claude-code", at: "2026-12-28T23:41:38.428Z" }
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
| `check` | As `diff`, but exits 1 when the change adds a finding of a gate-capable rule. Its help lists those rules, built from `Rules.GATE_CAPABLE` so the list cannot fall behind (`tests/design/test_check_help.py`). | `--base-ref REF` (required), `--layers FILE` |

`--layers FILE` is a TOML layer table used instead of the one found in `pyproject.toml`. `--json` prints the report's JSON document.

## Exit codes

- `list` and `diff` exit 0 on findings.
- Invalid paths, refs or layer configuration, and unreadable Python, exit 2, so an incomplete scan is never presented as an improvement. With a base, a parse error also exits 2; `list` lists a module that does not parse under `skipped (unparseable)` and exits 0.
- `check` exits 1 when the change adds a finding of a gate-capable rule, after the report is printed, and names the blocking keys on stderr: `oo-ratchet design check: N added gate-capable finding(s): (rule, module, symbol), ...`.

`DesignRun` (`design/enforcement/output.py`) scans once and renders the text and JSON report. For `check` it reads the added keys from the `tier0` and `tier1` lists of the JSON report and keeps those whose rule is in `Rules.GATE_CAPABLE`; any that remain make the run return 1. Asked to enforce without a ref, it raises `design check needs --base-ref`.

## The rules

`Rules` in `core/domain/findings.py` lists thirty-four rules in report order. Grouped by what they look for:

| Group | Rules |
| --- | --- |
| Classes that do not carry their weight | `stateless-single-method`, `stateless-function-bag`, `hollow-class`, `split-class`, `private-bundle`, `near-copy`, `empty-subclass`, `thin-wrapper`, `lone-implementation`, `refused-bequest` |
| Where a class or function lives and who sees it | `misplaced-class`, `too-visible`, `misplaced-function`, `insider-trading` |
| Data and behaviour apart | `getter-heavy`, `envied-data`, `feature-envy`, `message-chain`, `data-clump`, `primitive-params`, `middle-man` |
| State | `temporary-field`, `global-state`, `mutable-data` |
| Control flow and size | `tag-switch`, `loop-pipeline`, `split-cohesion`, `size-cap`, `thick-entry` |
| Layers and packages | `layer-import`, `domain-io`, `unlayered-module`, `concrete-cross-package-import` |
| Git history | `shotgun-surgery` |

Each rule carries a one-line description and guidance lines (`Rules.guidance`): the code smell it reports and when to leave the finding alone. `design list` prints them under the rule's heading when the rule has a finding. `docs/DESIGN.md` ("Code Smell Coverage") maps the 24 smells of Fowler's *Refactoring* to rules and metric gates. Three smells (Mysterious Name, Comments, Alternative Classes with Different Interfaces) have no rule; the advisor's smell review covers them (see [The advisor](../goal/advisor.md)). Divergent Change is not reported.

Rule modules under `src/oo_ratchet/design/` emit the findings, mostly one module per rule (`loop_pipeline.py`, `insider_trading.py`, `mutable_data.py`, `global_state.py`, `temporary_field.py`, `refused_bequest.py`, `near_copy_rules.py` and so on). They work over a syntactic index of the project's classes in `core/domain`; the checks are syntactic, not type or flow analysis. A receiver is typed only by a parameter annotation, a local annotation or a direct assignment from a project class constructor. A rule reports only where its evidence is clear: a missed case is accepted, a wrong finding is not.

Layer rules need a `[tool.oo-ratchet.layers]` table, read from the nearest `pyproject.toml` above the scanned package or from `--layers`. With no table there are no layer findings. With the fixed four-ring table, `stateless-single-method` and `stateless-function-bag` are not reported for classes in `adapters` or `entry` modules, and `concrete-cross-package-import` is not reported for entry modules or for imports of a strictly inner ring.

## The commit-history rule

`shotgun-surgery` is the one rule that reads git history, and only `design list` runs it (`DesignScanner` is given `history=selection.history()`; the merge-base comparison is not). It reports a set of three or more files that change together in at least four commits and in more than half of the commits that touch any of them (`MIN_FILES`, `MIN_TOGETHER`, `SHARE` in `design/shotgun_surgery.py`). A file is in at most one set.

`core/adapters/commitlog.py` and `commithistory.py` read the log; `core/domain/commitgraph.py`, `cochange.py` and `cochangepolicy.py` decide what counts. A commit that touches more than 30 of the scanned non-test files is left out (`MAX_FILES`), because it says nothing about which files belong together. A module and its own tests count as one file, and a file whose history two branches tell differently is left out. `design list` fails when git fails.

## Gate-capable rules

Twelve rules can make `design check` fail (`Rules.GATE_CAPABLE`): `layer-import`, `unlayered-module`, `thick-entry`, `size-cap`, `stateless-single-method`, `hollow-class`, `split-class`, `private-bundle`, `near-copy`, `empty-subclass`, `thin-wrapper` and `misplaced-class`. The first five were measured right at least 90% of the time on four adopter repositories (`docs/architecture/b4-design-precision.md`); the other seven each state a fact about the code. Every other rule is advisory and cannot fail a build. Only an *added* finding fails; existing findings do not.

## `diff` and `check`: comparing with the merge base

`--base-ref REF` scans the source at the git merge base of `REF` and `HEAD` in an isolated, detached temporary worktree that is removed afterwards, then scans the working tree, including uncommitted Python files. Without `--layers`, each tree discovers its own layer configuration; an explicit override applies to both scans. No baseline file or waiver is read.

Findings become `DesignKey` values of `(rule, module, symbol)` (`design/shadow_keys.py`). Line numbers and detail text do not take part. `KeyChanges` compares the base and current keys as multisets with `collections.Counter`, so an increase in the count of an existing key still counts as added debt. Added and removed keys are sorted. Two adjustments apply to the added keys: a `misplaced-class` key for a class the base tree already had is dropped (its user got room for it, or another user went away, so the change did not add it), and a class the change makes worse by several small-class rules is added once, by the rule reported first. Modules are dotted names rooted at the scanned package, so a rename appears as one removed and one added key.

Keys fall into tiers: tier 0 holds `size-cap`, `layer-import` and `domain-io` (`Rules.TIER0`); every other rule is tier 1. The report's verdict, in order:

1. Any added tier 0 key: `would-fail: tier0`.
2. Any added tier 1 key: `would-fail: tier1`.
3. Otherwise any removed tier 1 key: `good-deed: trade` (tier 2 regressions are accepted in that trade).
4. Otherwise any tier 2 per-file OO metric regression: `would-fail: tier2`.
5. A tier 2 improvement with no regression: `good-deed`; else `neutral`.

Text and JSON output have deterministic ordering. Goal mode reuses this tiering; see [Goal mode](../goal/goal-mode.md).

## Design evals

`evals/design/` holds one directory per seeded case; the test's catalogue lists twenty-two. Each has paired `bad/loans` and `good/loans` packages, a shared `behavior.py` and an `expected.toml` of `(rule, path, symbol)` keys. Some cases add a `layers.toml`. `tests/design/test_design_evals.py` checks recall, precision and ordering. A known false positive stays a strict `xfail`; a fixture is not edited to hide it. `make type` runs mypy once per variant because every variant uses the package name `loans`.
