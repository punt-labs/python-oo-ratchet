---
type: "Reference"
title: "Goal mode"
description: "The goal verbs, how a target is declared, how gaps group into ranked causes, the goalpost guard and the improve loop."
tags: [goal, ranking, improve]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T21:56:10.703Z
sources:
  - id: openwiki-source-9658f49f53a0cacb18b5913e
    resource: repo://src/oo_ratchet/core/application/goalguard.py
  - id: openwiki-source-93921006e836f487fd7392bb
    resource: repo://src/oo_ratchet/core/domain/causeids.py
  - id: openwiki-source-61945fecd51f9fc9bf5d58a4
    resource: repo://src/oo_ratchet/core/domain/causes.py
  - id: openwiki-source-2e32fc72adebadce015ebf49
    resource: repo://src/oo_ratchet/core/domain/gaps.py
  - id: openwiki-source-f756a685b07de6d5140cfd77
    resource: repo://src/oo_ratchet/core/domain/goalspec.py
  - id: openwiki-source-856036fccde969db18b49ca8
    resource: repo://src/oo_ratchet/core/domain/ranking.py
  - id: openwiki-source-14581eb6b2cf853bd462cf57
    resource: repo://src/oo_ratchet/core/domain/smallclasses.py
  - id: openwiki-source-dbb79dd4dabdaa01d8c9423b
    resource: repo://src/oo_ratchet/goal/cli.py
  - id: openwiki-source-59a91e50d47ac1a74fab44e1
    resource: repo://src/oo_ratchet/goal/improve.md
  - id: openwiki-source-d0d813f1a7babede573222d5
    resource: repo://src/oo_ratchet/goal/summaryrun.py
  - id: openwiki-source-9cf4a4de924a947766541eee
    resource: repo://tests/goal/test_goal_self_target.py
generated: { by: "claude-code", at: "2026-12-28T21:56:10.703Z" }
---

# Goal mode

`oo-ratchet goal` reports how far a package is from a target the repository declares, ranks the work that would close the distance, and supports an agent that works toward the target one fix at a time. Unlike the other gates it has no baseline file: the target lives in `pyproject.toml` and everything else is measured fresh (or derived from git history).

Related pages: [The design check](../gates/design.md), [The goal advisor](advisor.md), [The plugin and improve command](../plugin/improve-command.md). The design record is `docs/architecture/goal-mode-design.md`.

## Verbs

The `goal` noun (`goal/cli.py`) has four verbs. `show`, `summary` and `propose` run through `GoalVerb`, which runs `GateCommand` with an empty gate name (goal always enforces) and prints each verb's own JSON view under `--json`; `guide` takes no source. See [The noun-verb command tree](../architecture/command-tree.md).

| Verb | What it does |
| --- | --- |
| `show [SRC ...] [--namespace NS] [--json] [--next N \| --all \| --cause ID] [--base-ref REF]` | Measures every declared target and prints where the code stands and the next fixes in order (three by default). `--cause ID` prints status and advice for one cause; `--base-ref REF` adds the goalpost guard. |
| `summary [SRC ...] [--since SHA] [--json]` | Reports how the code moved since a commit, measured from git history in scratch checkouts at the starting commit and after each later one. Without `--since` it starts where the branch left `origin/main`, following first parents; it exits 2 when no `origin/main` shares history with `HEAD`. |
| `propose [SRC ...] [--cause ID] [--json] [--dry-run-prompt] [--shortlist]` | The model advisor and its smell review; see [The goal advisor](advisor.md). |
| `guide [--json]` | Prints `improve.md`, the instructions the improve slash command follows; under `--json`, `{"guide": "<text>"}`. It takes no source. |

The exit codes are meaningful to an agent that loops on them. Exit 0 or 1 is an answer; exit 2 is no answer (bad configuration, a file that does not parse, a missing directory, an unknown cause). `goal show` exits 1 only when an enforce-mode target is not met. A target in advise mode that is over its allowance prints `NOT MET` and still exits 0. Under `--json`, an exit-2 failure also prints one `{"error": ...}` object on standard output. An unexpected exception is logged and also exits 2.

## Declaring the target

The target is the `[tool.oo-ratchet.goal]` table in `pyproject.toml`, parsed by `GoalSpec.from_table` (`core/domain/goalspec.py`). Top-level keys are `mode` (default `advise`), `trade-cap` (default 5, a non-negative integer) and `llm` (the advisor settings). Every other key must be a supported check, and at least one must be declared. The supported checks are `layers`, `design`, `design-advisory`, `oo`, `coupling` and `suppressions`.

Each check table is a `Target` with an `allow` count (an integer of 0 or more, default 0) and an optional `mode`, `enforce` or `advise`, which defaults to the goal's mode. The `suppressions` table also takes an `accept` table of `pattern = [rules]`: the per-file ignores the repository keeps on purpose. Each accepted `(pattern, rule)` pair stops counting as a gap; a pair that `[tool.ruff.lint.per-file-ignores]` does not declare is a configuration error. Unknown keys are errors.

The `design-advisory` table alone takes a `reviewed` list: one record (`rule`, `path`, `symbol`, `reason`, optionally `detail`) for each advisory finding the repository looked at and left on purpose. A recorded finding is not counted and not ranked. A record that matches no finding in a scanned file, matches several, names a rule the target does not count or names a Tier 0 rule exits 2. The same list records a smell the advisor judges, with the smell's name as the `rule`; see [The goal advisor](advisor.md).

`DesignTargets` splits the design findings between two checks:

- `design` counts the gate-capable rules and may be enforced.
- `design-advisory` counts the rest, always advises, and refuses `mode = "enforce"` because those rules are wrong too often to fail a build on.
- A `rules` list may name which rules each counts; unknown rules, an empty list, a rule in both tables, and advisory rules in an enforced `design` are all errors.
- When a `layers` target is declared, it counts `layer-import`, `domain-io` and `unlayered-module`, so `design` leaves those out.

This repository declares a table for every check: `layers` is enforced and the rest advise, and every allowance is 0. Its `suppressions` table accepts `S101` and `S603` in `tests/*` and `S603` in `core/adapters/gitprocess.py`. `tests/goal/test_goal_self_target.py` pins the `layers` allowance at 0 and `layers` as the only enforced target.

## Gaps, tiers and causes

A `Gap` (`core/domain/gaps.py`) is one problem a check found, with a check, rule, module, symbol, tier, detail and size. Its identity (`key`) is check, rule, module and symbol; the detail is for people. The size is how far over its limit the problem is, as a share of the limit; a problem with no limit has size 1. The tiers rank importance, lowest first:

- Tier 0: layer and size problems.
- Tier 1: design smells.
- Tier 2: file metrics and suppressions.

Gaps that one fix clears together form a `Cause` with a stable id, `<check>:<body>`. `Causes.group` assigns each gap to a cause by an id built from its check and an escaped body, with `%` and `:` encoded so a colon is always a separator. For layers, an edge cause is named by the importing ring and the target module, so three domain modules importing one adapter module are one cause. The small-class rules (`near-copy`, `empty-subclass`, `thin-wrapper`, `hollow-class`, `split-class`, `stateless-single-method`, `private-bundle`, `lone-implementation`, `refused-bequest`, `misplaced-class`, `too-visible`) share one cause per package, `design:small-classes:<package>` (`core/domain/smallclasses.py`): each finding is small, but a package that holds many of them has one large problem, so their sizes add up. A data clump is named by a hash of the names it shares, so one clump in several modules is one cause. `Causes.check_of` rejects an id that is malformed or that no check would print, with `UnknownCauseError`.

A cause reports its `tier` (that of its worst gap), `clears` (its gap count), `size` (the total size of its gaps), `priority` (each gap's size weighted by its tier: 4 for tier 0, 2 for tier 1, 1 for tier 2), `modules` (distinct modules touched) and `facts()`, which describes up to five gaps and counts the rest.

## Ranking

`Ranker` (`core/domain/ranking.py`) orders causes by a fixed, model-free key (`Cause.rank_key`), ascending: enforced checks first, then the largest priority, then the lowest tier of the cause's worst gap, then the most gaps cleared, then the fewest modules touched, then the id string. The first three parts are policy; the rest make the order total. The tier weights replaced a strict tier-first order: `TIER_WEIGHT` in `core/domain/causes.py` records that, on four packages, the ten fixes listed first then held 43% of the largest package's total problem size, against 7% before. `goal show` lists the first N causes of this ranking, and the advisor's survey is built from the same ranking.

## The goalpost guard

An agent that cannot reach its target could edit the target. `goal show --base-ref REF` compares the goal tables at the merge base of `REF` and `HEAD` with the working tree and prints `WARNING: target changed since <sha>: <kind>: <detail>` (`core/application/goalguard.py`) when the goal loosened. The loosening kinds include an `allow` that rose, a removed target, an `enforce` mode that became `advise`, a design target that stopped counting a rule, an `accept` list that gained a pair (`accepts widened`), a `reviewed` list that gained a record (`reviewed grew`), and a raised `trade-cap`. It is a warning only: exit codes do not change, and an unresolvable `REF` exits 2.

## The improve loop

`goal guide` prints the packaged `improve.md` (`goal/improve.md`), the instructions an agent follows. In outline:

- Check for a clean tree and record the starting commit with `git rev-parse HEAD`.
- Each round first runs `oo-ratchet goal propose SOURCE_DIR`, the advisor, and takes the first step of its plan; typing the improve command is the consent to that call. If the advisor exits 2 (no key, switched off, or a setting refused) or exits 1 (no usable plan), the round runs `oo-ratchet goal show SOURCE_DIR --next 3` and takes the first fix instead. Either way it says in one line which of the two chose the cause. The plan's "Predicted impact on the score" is a guess and is never proved before the work. Code smells printed after the plan are unchecked advice: one is fixed only where it is in code the step already changes. The round then makes only that change, records the new scores with each existing gate's `update` verb (`oo-ratchet oo update --base-ref START SOURCE_DIR`, the same for `coupling`, and `suppressions update` and `layers update` without a base; a baseline still at the repository root under its old name counts and is moved by its update), runs the repository's checks and measures again.
- Keep the change only if the selected cause cleared (or, for the small classes of a package, it lists fewer classes than before; or it is a trade), the first level whose count changed went down, the gaps added at lower levels do not exceed the trade cap, no check that was within its allowance is now over it, and the repository's checks pass. Otherwise revert it with the baseline and audit files the update rewrote, and try another way; after three failed tries on one cause, stop and ask a person.
- A kept round lowers each check's `allow` to the gap count reached, when the counts cover every source the repository's gates scan, and commits that with the change. An allowance is debt to pay down: a met target with gaps still has work.
- Work from the large structure to the details, and prefer the fix that leaves less code: delete, inline or merge before adding a class, a Protocol or a module. A gap is not cleared by adding a class with no state of its own.
- An advisory design finding above Tier 0 is a judgement call. When the code is right as it is, the agent leaves it and adds a `reviewed` record with its reason, says so in the reply and the commit message, and moves to the next cause.
- The only edits to the goal tables are that lowering and such a reviewed record: never raise an `allow`, change a mode or remove a table. Never edit a baseline or audit file by hand or run a gate's `relax` or `rebaseline` verb, never add a suppression comment to hide a finding, and never open a pull request during the session. The advisor only plans: a step that would break one of these rules is skipped and the next ranked fix is used.
- Exit 1 from `goal show` means an enforce target is not yet met and is not a failure; only exit 2 means no answer.
- When it stops, it replies with why it stopped (no gaps left, rounds used up, or a person is needed; a met target with allowed gaps is not a reason to stop), a table of kept rounds with the counts by level after each (which `goal summary SOURCE_DIR --since START` prints from git), the reverted rounds and why, the net change, and each trade made.

See [The plugin and improve command](../plugin/improve-command.md) for how the slash command ships this guide.
