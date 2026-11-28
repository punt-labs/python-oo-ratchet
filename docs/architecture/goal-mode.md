# Goal mode: a target an agent pursues

Status: design, for PL-1791. Nothing here is built.

## The problem

Every gate today is a ratchet: it compares the code with an earlier state and
fails if the code got worse. A ratchet is a guard. An agent can satisfy it by
doing nothing, because "not worse" is true of an unchanged tree. Nothing tells
the agent what to work on, how far it is from done, or when to stop.

A goal is the other half. It names a state the code should reach, reports how
far the code is from it, and names the next step. An agent that is given a goal
keeps working until the goal holds. The ratchets stay as the guard that stops
the agent making things worse on the way.

## What the tool already has

- Findings keyed by `(rule, module, symbol)`, the same key the shadow check uses.
- Tiers: Tier 0 rules (`size-cap`, `layer-import`, `domain-io`) and Tier 1 rules
  (every other design rule), plus a list of gate-capable rules measured at 90%
  precision or better.
- A layers baseline: the forbidden import edges that are allowed today. Zero
  edges is the end state.
- OO targets per file, the suppression total and the coupling metrics.

A goal is a predicate over those numbers. No new measurement is needed for the
first version.

## The command

```text
oo-ratchet goal src/pkg/ [--target NAME] [--json]
```

- Exit 0: the target holds.
- Exit 1: the target does not hold. The report says how far and what to do next.
- Exit 2: bad input, as in `design`. An unreadable tree never reads as "met".

Illustrative text output. The three rule counts are this repository's on
2026-11-28, before the exemplar work. The next-step group and its size are an
example of the format; the tool does not compute them yet:

```text
goal: exemplar    NOT MET    distance 49

layers baseline     30 edges     target 0
domain-io           19           target 0
layer-import        30           target 0   (the same 30 edges)

next step (clears 12): application modules import source_set, an adapter
  design/scan.py, design/shadow.py, design/shadow_scan.py, layers/scan.py
  fix: the application ring declares a port; source_set implements it
```

`--json` prints the same facts: the target, per-rule distance, the ranked groups
and, for each group, the findings, the cause and the suggested fix.

## Declaring the target

The target is declared in `pyproject.toml`, next to the layer table, because the
adopter decides what "done" means for their repository.

```toml
[tool.oo-ratchet.goal]
target = "exemplar"
```

`exemplar` is a built-in preset. It holds when:

- the layers baseline has zero edges and no module is unassigned;
- every gate-capable design rule reports zero findings;
- every file meets all eight OO targets;
- no coupling cycle exists.

An adopter can also list rules and limits themselves:

```toml
[tool.oo-ratchet.goal.limits]
layer-import = 0
domain-io = 0
feature-envy = 5
```

Unknown rules or limits are errors, as for every other `[tool.oo-ratchet]` key.

## Distance

Distance is the number of findings above the limit, summed over the rules the
target names. It is unweighted on purpose: weights would be a second thing for
an adopter to argue about. The shadow check's tiers decide order, not size:
Tier 0 first.

## Choosing the next step

The planner turns the findings into groups that share a cause, then ranks the
groups.

- **Group by cause.** Findings that one change would clear belong together. In
  this repository, reading the 30 `layer-import` findings by hand, they fall
  into three causes: package `__init__.py` files re-exporting their `cli`,
  scorers that read files, and application code that imports adapter classes.
  The planner has to derive such groups from the findings; that is the work of
  build step 1. The group key is the rule plus the module or edge the findings
  point at.
- **Rank.** Most findings cleared first, then lower tier, then path, so the
  order is the same on every run.
- **Intention.** The planner keeps one group open until it is cleared or marked
  failed, so an agent does not drift between groups. A failed group is skipped
  and the report says so.

The default planner needs no network and no model. It reads the rule's reason
line and names a fix from a fixed table: "extract a port", "split into a pure
part and an adapter", "move the class to the ring it belongs to".

## Where an LLM fits

Choosing the group is a ranking problem the tool can solve. Producing the
change is not: someone has to propose how to split `oo/scorer.py`. That is the
one step where an LLM is useful, so it is the only step where the tool calls
one.

```text
NextStepPlanner (Protocol, application ring)
    plan(group) -> Proposal | None

RankedPlanner   default; no model; names the group and the fix kind
LlmPlanner      adapter; calls a model API; returns a patch for the group
```

The proposal is a patch. The tool never trusts it:

1. Apply the patch to a scratch copy of the tree.
2. Run the checks the repository declares (`verify = "make check"`).
3. Accept the patch only if distance fell, no ratchet regressed and the checks
   pass. Otherwise discard it and mark the group failed.

The deterministic tool owns the goal test, the distance and the acceptance of
every step. The model proposes; the gates decide. A bad proposal costs one
rejected step.

Constraints:

- Opt in per repository: `[tool.oo-ratchet.goal.planner] kind = "llm"`.
  Without it, no source leaves the machine.
- The call sends the group's findings and the source of the modules involved,
  nothing else, within a token budget the config sets.
- The API key comes from an environment variable the config names. It is never
  written to a log.
- Logging and telemetry follow the Punt Labs standards: diagnostics to the
  existing log, telemetry rows hold an outcome and a duration, no repository
  content.
- If the API fails or verification cannot run, the tool reports the distance
  and stops. It does not guess.

## The pursue skill

A slash command, `/oo-ratchet:pursue`, flips an agent into goal mode:

1. Set the session goal to "`oo-ratchet goal` exits 0".
2. Run `goal --json`. Take the group at the top of the list.
3. Fix it the repository's way: failing test first, one PR per unit, local
   review, demo, merge gate.
4. When three or more groups are independent, run them in parallel worktrees.
5. Repeat until the command exits 0. Stop and ask only at a real design fork,
   with a recommendation.

This repository's exemplar work is the first run of that loop and supplies the
text of the skill.

## Build order

1. `oo-ratchet goal` with the `exemplar` preset and `limits`, text and `--json`,
   ranked groups, no model. This is the change a user notices first. Test: a
   fixture tree with known findings gives a known distance and a known order.
2. The pursue skill, using only step 1.
3. `NextStepPlanner` and the scratch-tree verification loop, with a fake planner
   in the tests.
4. `LlmPlanner`, opt in.

## Open questions for Jim

- Is `exemplar` the right name for the preset, or should there be a ladder
  (for example `adopted`, `layered`, `exemplar`)?
- Should `goal` be a gate in CI (exit 1 fails the build), or report-only until a
  repository turns that on?
- Which model API and which model does the first `LlmPlanner` target?
