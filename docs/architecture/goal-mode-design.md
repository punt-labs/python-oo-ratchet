# Goal mode: technical design

Status: the design record for PL-1791, ratified by Jim on 2026-11-28 with all
remaining open decisions accepted as recommended (rulings R21 to R30). Goal mode
is built; `docs/REFERENCE.md` and `docs/CONFIGURING.md` specify how it behaves
today. This record implements the product brief, `docs/product-goal-mode.md` (removed since; read it at `de695e5`). Other files it cites that have since been removed, such as `docs/clean-architecture-plan.md`, are read at `aeffcbe`.
Its citations are files and lines at commit `aeffcbe`, before the build.

## What this document covers and what was read

The document settles five things the brief left open: how a repository declares
its target, how distance is computed, how work is grouped and ranked, how the
command behaves, and how an optional advisor (a language model) is called and checked. It ends
with a build order, a test plan, failure modes and the rulings that settled the open decisions.

Rulings that bind this design:

- R1. The goal is one opinion: object-oriented Python built to Clean
  Architecture. The tiers (layers first, then design smells, then file-level
  metrics and suppressions) and the four-ring layer table are that opinion
  written as checks. Other kinds of goal are out of scope.
- R2. The tool is something an agent pursues toward a target, not only a guard
  that stops regressions. Every check, existing or new, can advise or enforce.
- R3. Rounds commit and never open a pull request.
- R4. Trades are allowed, worked from the large structure down, with a cap
  (`trade-cap`, default 5). The stop rule is "the only fix hurts a
  higher-priority count".
- R5. The command's text output and the slash command's prompt are written as
  prompts.
- R6. The slash command is `/oo-ratchet:improve`, shipped in an `oo-ratchet`
  Claude Code plugin.
- R7. The advisor calls the OpenAI SDK directly, through one narrow
  port. The design does not abstract the whole API. The SDK is a plain
  dependency of oo-ratchet. DSPy is not used.
- R8. OpenAI's Decisions API is a second narrow port, used to evaluate results
  and not by the advisor at first.
- R9. The `design` command's `--shadow-check REF` flag is replaced by
  `--base-ref REF`, matching the other gates. REF names a ref; the comparison
  base is its merge base with HEAD. There is no alias and no deprecation
  period, and `--enforce` needs `--base-ref`.
- R10. The tools are not public and every adopter is an internal client, so
  breaking callers costs nothing. The five callers (vox, quarry, lux, z-spec and
  punt-kit) update their Makefiles and CI in one coordinated change. PR 79 (merged, 40e8af5) shipped the
  `--base-ref` rename of R9. The release workflow does publish `punt-oo-ratchet`
  to PyPI, and the README quick start teaches the old syntax. Jim ruled the
  audience internal, so copies installed independently of the five callers are
  not supported. Unit 17 renames the commands and updates the docs that teach
  them, and the CHANGELOG says so.
- R11. Advise mode exits 0 even when the goal is unmet, and only an
  enforce-mode target exits 1. Enforce is set per check, not once for the whole
  goal. JSON carries `met` so an agent decides "done" from it, not from the
  exit code.
- R12. The command map is noun-then-verb for all six commands (the five
  existing ones and `goal`), with no aliases and no recorded exception. Jim
  approved it.
- R13. The OpenAI SDK is a plain dependency of oo-ratchet, not an optional
  extra. The adapters import it at module level; the domain and application
  rings never do. The cost is that vox, quarry, lux, z-spec and punt-kit
  install the SDK too.
- R14. The advisor's whole opt-in is the API key variable plus `--propose` on
  that run. There is no per-repository switch to turn it on, and the base URL
  comes only from the environment. A repository can still forbid the advisor,
  and `--judge`, with `enabled = false`.
- R15. The advisor's `model` setting takes a tier (`low`, `medium`, `high`) or
  an exact model id. The tool maps tiers to current model ids in one table that
  each release updates, and `high` is the default tier. The setting is `model`
  plus `effort`: the live test (2026-11-29) showed that the tiers are models
  (`low` is `gpt-6.1-terra`, `medium` is `gpt-6.2-sol`, `high` is
  `gpt-6.2-astra`) and that `reasoning.effort` (low, medium, high) is a second,
  independent setting that all four probed models accept. These models reject
  `temperature`. The tier ids are aliases that can change under the tool.
  Unit 12 adds the `effort` key.
- R16. The session summary is derived from git with `goal summary --since SHA`
  (the noun-then-verb spelling of `--summary --since SHA`). There is no state
  file and no log the tool writes; each round's commit is the record.
- R17. The advisor hands the cheaper agent a step-by-step plan. The tool prints
  the plan and writes no files. A verified patch, written into a scratch
  checkout and applied with `--apply`, is not part of the design.
- R18. The four existing checks (`oo`, `coupling`, `suppressions`, `layers`)
  get a `mode` key that defaults to today's enforce. It is built as its own
  unit (Unit 13).
- R19. The Decisions API's first use is not chosen and does not need to be yet.
  The `Judge` port, the `--judge` modifier and ruling R8 stand. The guide
  supports only the model `gpt-6-luna`, so the setting for it is a fixed model
  name, not a tier.
- R20. The advisor does not code. It only plans, as a step-by-step plan
  (R17), and the main agent implements. The advisor never writes code, files or
  patches.
- R21. Enforce is set per check, with `design` split into `design`
  (gate-capable rules) and `design-advisory`. Alternative rejected: one mode
  for the whole goal. Cost to reverse: high after release, because the config
  schema rejects unknown keys.
- R22. `mode = "enforce"` on `design-advisory` is a config error, because those
  rules are right 10% to 67% of the time (`DESIGN.md` 290-310;
  `enforcement/output.py` 43-51 already blocks only gate-capable keys). Cost to
  reverse: low, one validation.
- R23. Distance ignores baselines: a baselined violation still counts as a gap,
  because the baseline is a guard and the goal is a destination (`docs/LAYERS.md`
  34-37). Counting only gaps not in the baseline would make "done" equal "no
  regression". Cost to reverse: medium, because reported distance changes for
  adopters with baselines.
- R24. The config home is `[tool.oo-ratchet.goal.<check>]` tables in
  `pyproject.toml`, validated with unknown keys as errors (evidence:
  `coupling/config.py` 66-69, `layer_config.py` 23-25; no reader validates the
  parent table, `sources.py:142`, `telemetry_settings.py:6,52`). Rejected: a
  separate file, a named profile. Cost to reverse: high after release.
- R25. `/oo-ratchet:improve` is delivered by an `oo-ratchet` Claude Code plugin
  whose command runs `oo-ratchet goal guide` and follows it, so the instructions
  live in the tool and match its commands. The plugin standard gives every
  command a plugin prefix, which a per-repository stub cannot have. Rejected: a
  stub per repository, an MCP tool, text written into `CLAUDE.md` (forbidden by
  `tool-enable-disable.md` 2.1). Cost to reverse: low.
- R26. The model never ranks. Ranking is deterministic and model-free, and the
  advisor only proposes a plan. With `--cause` it plans the named cause. With no
  cause it is given every finding, including those within an allowance, and
  chooses the next step or few steps itself, large structure first, then plans
  them with the source of the modules involved open; it never returns a plan for
  the whole codebase (greedy, one move at a time, measured after each). The
  deterministic ranking still decides what `goal show` lists.
- R27. The plan has the form of an ordered list of steps (file, change, reason)
  as JSON. The tool prints it as a numbered list, writes no files and never
  commits, and `--propose` needs no clean work tree. Rejected: a model-written
  unified diff, which fails often on hunk positions, and whole-file
  replacements applied in a scratch checkout, which R17 drops. Cost to reverse:
  low.
- R28. A round's change is accepted when the ordered accept test passes (the
  first tier whose total changed went down, and the new lower-tier gaps are
  within `trade-cap`, default 5) and the repository's own checks pass. The
  agent applies this test to its own change. Rejected: accept when the total
  fell, which allows trading a Tier 0 gap for fifty Tier 1 findings; accept only
  when no count rose, which forbids every trade. Cost to reverse: low.
- R29. The goalpost guard is added in the last unit (Unit 15) as a warning, not
  a failure, so an agent that loosens `allow` is visible. It needs a merge base,
  so it is optional. Cost to reverse: low.
- R30. The ranking order is enforce-mode causes first, then priority, then
  tier, then gaps cleared, then fewest modules touched. Priority is the sum of
  each gap's size (how far over its limit, as a share of it; 1 with no limit)
  times its tier's weight: 4, 2, 1 for tiers 0, 1, 2. Rejected: tier before
  size, because on punt-kit the first ten fixes then held 7% of the total
  problem size against 43% with the weights, and the fifth largest problem was
  listed 41st against 9th; size with no weight, because a forbidden import then
  counts no more than a file measure. Cost to reverse: low.

Read:

- The product brief, `docs/product-goal-mode.md`, read from branch
  `goal-mode-design`; and `CLAUDE.md`, `docs/WORKFLOW.md`, `docs/LAYERS.md`, `docs/DESIGN.md`,
  `docs/clean-architecture-plan.md`, `docs/CONFIGURING.md`, and the
  diagnostics and telemetry section of `docs/REFERENCE.md`.
- Code: `src/oo_ratchet/gates.py`, `__main__.py`, `gate_options.py`,
  `usage.py`, `telemetry_settings.py`, `logging_config.py`;
  `core/domain/findings.py`, `design_result.py`, `exits.py`, `scores.py`,
  `metrics.py`, `verdicts.py`, `errors.py`, `layer_config.py`;
  `core/application/policy.py`, `ports.py`, `operation.py`, `check.py` (head);
  `core/adapters/outcomelog.py`, `pyprojectconfig.py`, `gitrepo.py` (outline),
  `scoredtree.py` (outline); `design/cli.py`, `output.py`,
  `enforcement/output.py`, `gateinput.py`, `scan.py`, `comparison.py`,
  `shadow_keys.py`, `shadow_report.py`; `layers/cli.py`, `scan.py`,
  `failures.py`, `suggest.py` (head); `coupling/config.py`, `gateinput.py`,
  `thresholds.py`; `oo/thresholds.py`; `sources.py` (select);
  `pyproject.toml` (the whole file, including the layers table);
  `tests/test_gate_boundaries.py`, `tests/test_docs_structure.py` (head).
- Not read line by line: the internals of the individual design rule modules
  (`class_rules.py`, `data_rules.py` and the rest), the OO and coupling
  scorers, and the suppression scanner. The design uses their documented
  behaviour in `DESIGN.md` and their entry points. Where the design depends on a scorer
  detail, the unit that touches it re-reads it first.
- Punt Labs standards, read from `punt-kit/standards/`: `logging.md`
  (LOG-1 to LOG-16), `telemetry.md` (TEL-1 to TEL-10), `cli.md` (CLI-1 to
  CLI-18), `tool-enable-disable.md` (2.1 to 2.3), and
  `punt-kit/lang-rules/python/python-logging.md` (PY-LOG-1 to PY-LOG-5).
- LLM adapter study: `cryptd/internal/inference/client.go` (all 188 lines),
  `langlearn-types/src/langlearn_types/protocols.py`,
  `langlearn-imagegen/src/langlearn_imagegen/providers/__init__.py` and
  `providers/openai.py`, and the `pyproject.toml` of `langlearn`,
  `langlearn-anki`, `langlearn-types`, `langlearn-imagegen` and
  `langlearn-tts`.
- OpenAI's Responses API and Decisions API behaviour comes from OpenAI's
  published documentation, including the Decisions guide at
  <https://developers.openai.com/api/docs/guides/decisions>. The Responses API
  points were run against the live API on 2026-11-29 (Design 8, "Live test
  results"); the Decisions API has not been run, and Unit 14's integration
  test must confirm it.
- Goal-driven agent theory was consulted from general knowledge of the
  literature (goal-based agents, GPS and means-ends analysis, STRIPS, BDI,
  heuristic search), not from a file in the workspace. No page citations are
  given.

Evidence. Two checks were executed, not just read. The ring placement section
and Design 8 give the details.

| Check | Scope | Result |
|-------|-------|--------|
| Search for DSPy | Every `*.py`, `*.toml`, `*.lock`, `*.md` and `*.txt` file under the Punt Labs workspace, the `uv.lock` files of three repositories, their git history on every ref, and their `.venv` directories | No match anywhere (Design 8) |
| Ring classification | The proposed `core/` module names and the `goal` entry modules, classified with `LayerConfig` built from this repository's `pyproject.toml` layers table | 24 `core/` modules in the intended ring, 0 mismatches (ring placement section) |

## Terms in plain words

| Term | Meaning |
|------|---------|
| Target | A statement of what "done" means for one check, written in `pyproject.toml`: for example "no layer violations" or "at most 19 suppressions". |
| Check | One of the tool's measurements: `layers`, `design`, `oo`, `coupling`, `suppressions`. |
| Gap | One unit of work the code still owes a check: one forbidden import, one design finding, one file metric over its limit, one suppression comment. |
| Distance | How many gaps the tree has, counted per check and per tier. Zero gaps over the allowance on every target means the target is met. |
| Tier | The existing priority class of a finding. Tier 0 is `size-cap`, `layer-import` and `domain-io`; Tier 1 is every other design rule; Tier 2 is OO metrics (`DESIGN.md` lines 256-271). |
| Cause | A group of gaps one change can plausibly remove together, such as "six modules import `source_set` from an outer ring". |
| Step | The cause the tool names as the next piece of work, with a reason and advice. |
| Advise / enforce | Advise reports and never fails. Enforce exits 1 when the target is not met. |
| Planner | The part that turns a cause into a step: advice text, and optionally a model's plan. |
| Round | One pass of the loop: fix one cause, check the result, and commit. |
| Agent | A language-model coding assistant, such as Claude Code, that edits the code and runs the tool. |
| Trade | A change that removes a higher-level gap and adds some lower-level gaps. |
| Trade cap | The most new lower-level gaps one round may add and still be kept. Config key `trade-cap`, default 5. |
| Advisor | The optional language model the tool asks what to do next: given every finding it picks the next step or few steps and plans them (Design 8). It plans; it does not write code. |
| Plan | An ordered list of steps (file, change, reason) a model proposes for one cause. The tool prints it; the agent carries it out. |
| Scratch tree | A throwaway checkout of one commit, used by `goal summary` to measure past rounds. Nothing in it reaches the real work tree. |
| Ring | One of the four layers `entry`, `adapters`, `application`, `domain` (`docs/LAYERS.md`). |

## Goal-driven agent theory: what is adopted and rejected

| Theory | Adopted | Rejected | Where it lives |
|--------|---------|----------|----------------|
| Goal-based agent (an agent picks actions by whether they bring the world nearer a goal test) | The tool is the goal test and the measure of nearness. The coding agent is the actor. The tool never edits code on its own. | A utility-based agent that trades goals off with a weighted score: the design check with `--base-ref` (it compares the merge base of REF and HEAD with the working tree) rejects weighted sums (`DESIGN.md` 256-271). | `GoalSpec.met`, `Distance` |
| Means-ends analysis (GPS: find the difference between state and goal, pick the biggest, apply an operator that reduces it) | The ranking picks the difference that blocks the most important target first, then the one that removes the most gaps. Each remedy is an operator chosen by the kind of difference. | GPS's recursive sub-goals ("to apply this operator first achieve its precondition"). The coding agent handles preconditions; the tool re-measures after each step instead. | `Ranking`, `Remedies` |
| STRIPS operators (precondition, add list, delete list) | Each step states its delete list (the gap keys it must remove) and the add list it must keep empty (no new gaps). Verification checks that postcondition by measuring. | Searching over operator sequences. The effects of a code change cannot be written down in advance; they can only be measured. | `Step.clears`, the loop's accept test |
| BDI (beliefs, desires, intentions; keep an intention until done or failed) | Beliefs are the latest measurement, rebuilt on every call and never cached. Desires are the declared targets. The intention is the chosen cause, kept by its stable id until it is cleared or has failed three attempts. | A stored intention, deliberation cycles and multi-agent commitment. The tool stays stateless so an adopter changes no state file. The agent holds the id. | `Snapshot`, `--cause ID` |
| Heuristic search (greedy best-first, hill climbing, A*) | Greedy best-first on a fixed priority key, and hill climbing with a strict, ordered accept test: a move is kept only if the highest level whose count changed went down and the new lower-level gaps stay within the trade cap (Design 2). | A*, because no admissible cost model exists for "effort to refactor". Backtracking beyond reverting a change the accept test rejects. | `Ranking`, `Distance.improves` |

The known weakness of hill climbing applies. A cause whose only fix makes a
higher-priority count worse is a plateau. The design does not hide it: the
improve prompt tells the agent to stop and ask a person at that point, which is
the "real design fork" the brief names. A fix that trades a higher-level gap for
a few lower-level ones is not a plateau; the accept test allows it, up to the
trade cap.

## Design 1: the target and how a repository declares it

Choice. A repository declares its target in `pyproject.toml`, in one table
per check under `[tool.oo-ratchet.goal]`. The presence of a check's table is
the declaration that the check is part of the target. Example (this
repository's intended target):

```toml
[tool.oo-ratchet.goal]
mode = "advise"                 # default mode for every target below
trade-cap = 5                   # most new lower-level gaps one round may add; 5 when unset

[tool.oo-ratchet.goal.layers]   # layer edges, IO edges, unassigned modules
mode = "enforce"
allow = 0

[tool.oo-ratchet.goal.design]   # gate-capable design rules only
mode = "enforce"
allow = 0

[tool.oo-ratchet.goal.design-advisory]   # the other design rules; advise only
allow = 0

[tool.oo-ratchet.goal.oo]       # (file, metric) pairs missing an absolute target
mode = "enforce"
allow = 0

[tool.oo-ratchet.goal.coupling]
mode = "enforce"
allow = 0

[tool.oo-ratchet.goal.suppressions]
mode = "enforce"
allow = 19                      # the count the repo holds today

[tool.oo-ratchet.goal.llm]      # optional; Design 8. Omit it to use every default.
enabled = false                 # forbids the advisor in this repository
```

Keys, all validated, none guessed:

| Table | Key | Type | Default | Meaning |
|-------|-----|------|---------|---------|
| `goal` | `mode` | `"advise"` or `"enforce"` | `"advise"` | Mode of every target that sets none. |
| `goal` | `trade-cap` | integer, 0 or more | 5 | Most new lower-level gaps one round may add and still be kept (Design 2). 0 forbids trades. The prompt and the command's output print the configured value. |
| each check | `mode` | same | the `goal` mode | Mode of this target; enforce is set per check (ruling R11). |
| each check | `allow` | integer, 0 or more | 0 | Gaps the target tolerates. Met when the count is at most `allow`. |
| `design` | `rules` | list of rule names | the gate-capable rules not counted by `layers` | Which design rules count. |
| `design-advisory` | `rules` | list of rule names | every non-gate-capable rule | Which advisory rules count. |
| `design-advisory` | `reviewed` | list of tables: `rule`, `path`, `symbol`, `reason`, optional `detail` | none | Findings left on purpose. Each is not counted and not ranked. |
| `goal.llm` | see Design 8 | | | |

Validation. A `GoalSpec.from_table` classmethod, in the same style as
`CouplingConfig.from_table` (`coupling/config.py` lines 62-76), raises
`GoalConfigError` for: an unknown check table, an unknown key (the message
names the keys, as `unknown [tool.oo-ratchet.coupling] keys: [...]` does), a
wrong type, a negative `allow` or `trade-cap`, an unknown rule name, a rule listed in two
targets, a rule that `layers` already counts (see Design 2), `mode =
"enforce"` on a target holding any advisory rule (Design 3), and no check
table at all. `goal` exits 2 on any of them (Design 4).

The target is one opinion. The tiers and the four-ring layer table are fixed
by the tool, not configured; a repository chooses only how many gaps each check
may have, which checks enforce, which design rules count, and the trade cap.

Why nothing existing breaks. No existing reader validates the whole
`[tool.oo-ratchet]` table. Each reads its own sub-table:
`sources.py:142` reads `namespace` and `roots`, `telemetry_settings.py:52`
reads `telemetry` and says other keys "are ignored here" (line 6),
`coupling/config.py:53`, `layer_table.py:46` and `suggest_facts.py:240` read
their own named tables. A `goal` table is invisible to all of them, so an
adopter adds it without changing any existing check result or state file,
which the brief requires.

Rejected alternatives.

- A separate file (`.oo-goal.toml`). It adds a file beside the state files and
  a second place to look. The existing home for settings is `pyproject.toml`.
- A named profile (`profile = "clean-architecture"`). It hides what "done"
  means and cannot say "19 suppressions are allowed". It can be added later as
  a shorthand that expands to these tables; it cannot replace them.
- A target defined as the best state ever reached. That is the ratchet's
  definition. It is a guard, not a destination, and the brief separates them.
- Command-line flags only. A flag is not reviewable in a pull request and the
  agent cannot read it from the repository.
- One `rules` list on one `design` table. It forces one mode on rules whose
  measured precision runs from 100% to 10% (`DESIGN.md` 290-310). Splitting
  into `design` and `design-advisory` makes the mode follow the precision.

## Design 2: the distance function

Choice. Distance is an absolute count of gaps over the working tree, per
check, with the existing tier of each gap. It is a vector of integers, not a
score. Each check's reader returns a list of `Gap` values:

```python
@dataclass(frozen=True, slots=True)
class Gap:
    check: str      # "layers" | "design" | "design-advisory" | "oo" | "coupling" | "suppressions"
    rule: str       # design rule name, metric name, or "layer-edge" / "io-edge" / ...
    module: str     # the thing's name in its check's own vocabulary
    symbol: str     # "" when the check has none
    tier: int       # 0, 1 or 2
    detail: str     # human text; never part of identity
```

The identity of a gap is `(check, rule, module, symbol)`, a multiset like the
design check's `DesignKey` (`shadow_keys.py` lines 13-18): line numbers and
detail do not count, and a repeated key is repeated work.

| Check | Read from | One gap is | `rule` / `module` / `symbol` | Tier |
|-------|-----------|------------|------------------------------|------|
| `layers` | `LayerScan.violations`, `.io_edges`, `.unassigned`, `.problems` (unresolvable imports and layers that claim no module; `layers/scan.py`) | one violating import edge, one domain IO edge, one module no layer claims, one layer that claims no module | `layer-edge`, `io-edge`, `unassigned-module` or `unmatched-layer` / source module (the layer name for `unmatched-layer`) / target module (empty for the last two) | 0 |
| `design` | `DesignScanner(...).result.findings` (`design/scan.py`), modules keyed with `DesignScanner.module_key` as the `--base-ref` scan does | one finding of a counted rule | the finding's rule / module / symbol | 0 for `size-cap`, `layer-import`, `domain-io`; else 1 |
| `design-advisory` | same scan | same | same | 0 or 1 by the same set |
| `oo` | scores vs `GatePolicy(OO_METRICS.items)` (`oo/thresholds.py`), `Metric.meets` | one (file, metric) pair missing its absolute target | metric name / repo-relative path / "" | 2 |
| `coupling` | `GateInput.measurement` and `.policy` (`coupling/gateinput.py` 30-57), per-path caps applied by `GatePolicy.for_path` | one (file, metric) pair missing its target | metric / path / "" | 2 |
| `suppressions` | the `Tally` (`core/domain/tallies.py`) | one suppression comment, repeated per count | category / path / "" | 2 |

Rules:

1. Distance holds one count per target, plus totals per tier. `met` for a
   target means count at most `allow`; overall `met` means every target is met.
   The excess shown to the user is `count - allow`. An unmet target's allowance
   covers its least important gaps first (the highest tier number first), so
   the tier counts shown are those of the gaps that remain and sum to the
   excess. Within a tier the gap key fixes the internal order only to make it
   deterministic; it has no effect on any reported number (tier counts, totals,
   JSON).
2. Each real problem is counted once. `layers` already reports every forbidden
   import edge, every domain IO edge (the purity edges) and every unassigned
   module at 100% precision. When a `layers` target is declared, the design
   rules `layer-import`, `domain-io` and `unlayered-module` are excluded from
   `design` and `design-advisory`, and listing one in `rules` is a config
   error. Without a `layers` target the design rules count as written. This
   avoids double counting a single import as an edge and as a design finding
   (the two count differently: `LAYERS.md` line 72 and `docs/clean-architecture-plan.md`
   lines 499-505).
3. Baselines are ignored. A violation held in `.punt-labs/oo-ratchet/layers-baseline.json` is
   still a gap. The baseline is the guard (the ratchet), the target is the
   destination; this repository's layers baseline is empty, so the difference
   shows only in adopters. Ruling R23 keeps
   this.
4. A file the scanners cannot parse is not a gap. `goal` exits 2 and lists the
   files, as `design` does ("rather than presenting an incomplete scan as an
   improvement", `DESIGN.md` 275-277).
5. Comparing two distances for "did it improve" works from the large structure
   down to the details. `after.improves(before, trade_cap)` compares the Tier 0
   totals, then Tier 1, then Tier 2. The first tier whose total changed must
   have gone down. The new gaps the change added at lower tiers than that one
   must not exceed `trade_cap` (the `trade-cap` key, default 5; 0 forbids
   trades). A change may therefore trade a big problem for a few small ones,
   never the reverse. The cap stops one Tier 0 gap being traded for fifty
   Tier 1 gaps, which a bare lexicographic test would accept. When no tier's
   total changed, the change does not improve. A sum is never used. A kept
   trade is named in the commit message and in the session summary.

Rejected alternatives.

- A weighted scalar score. The weights are arbitrary, and the repo's own design check refuses weighted sums (`DESIGN.md` 266-267).
- A percentage or health score. It hides zero, and it is not tied to work:
  adding code changes the denominator.
- Distance as change from the baseline or the merge base. That is what the
  ratchets and `design diff --base-ref` already report. A goal is absolute.
- Counting magnitude (how far over a limit a metric is). It is used only to
  break ties in ranking (Design 6), never in distance, so distance is zero
  exactly when the target is met.
- One shared gap list for the design check's keys and layers edges merged by
  matching names. A design `layer-import` key names an imported symbol and a
  layers edge names a module pair; the two do not map one to one (`DESIGN.md`
  284-289 says the same of the `--base-ref` scan).

Tier ownership. The Tier 0 set lives today in `KeyChanges.TIER0`
(`design/shadow_keys.py` line 24). New core modules may not import `design`
(`tests/test_gate_boundaries.py` 65-76), so Unit 2 moves the set to
`Rules.TIER0` beside `Rules.GATE_CAPABLE` (`core/domain/findings.py` line 70)
and makes `KeyChanges` read it. One source of truth.

## Design 3: advise and enforce

Choice. One `Mode` value (`ADVISE`, `ENFORCE`) is defined once, in the domain
ring, and every goal target carries one. Resolution: the target's `mode`, else
the `goal` table's `mode`, else `advise`.

Behaviour:

- Advise (ruling R11): the report states the distance and the next step. The exit code is 0
  whether or not the target is met.
- Enforce: the exit code is 1 when the target is not met.
- Overall: exit 1 when any enforce-mode target is not met, else 0.
- JSON always carries `met` (every target, advise included) and, per target,
  `mode` and `met`. An agent decides "am I done" from `met`, never from the
  exit code, so advise-mode targets still define done for it.

Gate-capable rules. Only rules measured right at least 90% of the time may be
enforced (`DESIGN.md` 290-310; `Rules.GATE_CAPABLE`, `findings.py` 70-80): that
is the line the existing `design check` already draws (`enforcement/output.py` 43-51).
`design` holds exactly those, so it may be enforced. `design-advisory` holds the
rest and a config of `mode = "enforce"` on it is an error: the tool refuses to
fail a build on a rule that is wrong more than a third of the time.
`design-advisory` never inherits enforce: it resolves to advise unless it sets
`mode = "enforce"` itself, and that is an error. A `goal` table that says
`mode = "enforce"` therefore does not turn the advisory rules on. `layers`,
`oo`, `coupling` and `suppressions` are existing hard gates and may be enforced.

Answer to the brief's open question, whether enforce is set per check or once
for the whole goal. Enforce is per target, as above. A repository can enforce
`layers` while advising on everything else.

The existing commands. Ruling R2 says every check, existing or new, can advise
or enforce. Inside goal mode that holds from Unit 1. The four existing gates
(`oo`, `coupling`, `suppressions`, `layers`) get their own advise mode as a
separate build unit (Unit 13, ruling R18). It adds a `mode` key to each gate's own table,
defaulting to today's `enforce`, so no adopter's exit code moves until the
adopter sets `mode = "advise"`. `design` already advises unless run as
`design check --base-ref REF`. Ruling R18 settles it.

Rejected alternatives.

- One mode for the whole goal. It cannot express the example in ruling R2's
  discussion: enforce "no layer violations", advise on the rest.
- A mode per rule. The config grows by 17 keys and the mode would not follow a
  natural boundary; precision does, and the `design` / `design-advisory` split
  already follows it.
- Exit 1 whenever the goal is unmet, whatever the mode. It breaks the rule that
  advise never fails.
- A `--enforce` run flag on `goal`. The config already says it, and a flag
  invites a command line that disagrees with the reviewed file. It can be added
  later at the cost of one flag.

## Design 4: command line and exit codes

Choice. A sixth gate name, `goal`, in the `GATES` dictionary
(`gates.py` 13-19) and in `Dispatcher.USAGE` (`__main__.py` 24-27). That gives
it the existing diagnostic log and the `oo-ratchet.cli.goal` usage event for
free, because `Usage` declares one event per `GATES` key (`usage.py` 73-83).
The command is built on the shared `GateSpec` and `GateCommand`
(`gate_options.py` 88, 192), as the other gates are.

```text
oo-ratchet goal [SRC ...] [--namespace NS]   # report: distance and the next fixes, as a prompt
    [--next N]                               # how many fixes to list (default 3)
    [--json]                                 # one JSON value on stdout
    [--all]                                  # list every cause
    [--cause ID]                             # status and advice for one cause
    [--summary --since SHA]                  # how the code moved since a commit
    [--judge]                                # with --summary or --cause: ask the Judge (Design 8)
    [--propose [--dry-run-prompt]]           # Design 8
    [--guide]                                # print the slash command's prompt
```

`--summary`, `--propose` and `--guide` are actions (mutually exclusive); the
rest are modifiers. `--since` needs `--summary`; `--dry-run-prompt` needs
`--propose`; `--judge` needs `--summary` or `--cause`; the existing `Needs`
rule type states that (`gate_options.py` 71-86). Nine new fields join
`GateOptions` (`propose`, `guide`, `dry_run_prompt`, `all`, `cause`, `next`,
`summary`, `since` and `judge`), taking it from 21 to 30 fields. That growth is the price of the repo's "one option set" decision
(`docs/clean-architecture-plan.md` 412-418).

The block shows the report in its flag form. Under the approved noun-then-verb
spelling (ruling R12 and the command glossary) the report is
`oo-ratchet goal show SRC`, the summary is `goal summary SRC --since SHA`, the
prompt is `goal guide`, and the advisor's plan is `goal propose SRC`. The modifiers
(`--next`, `--all`, `--cause`, `--json`, `--judge`, `--dry-run-prompt`) keep
their spelling.

`--judge` is the one entry point of the `Judge` port (Design 8, "Judging
results"). With `--cause ID` or `--summary` it sends the result to the Judge.
The question set is empty until the first use is chosen (ruling R19). With no
questions configured, `--judge` sends nothing and exits 2 with the message "no
judgment configured". Once questions exist, it prints each verdict as a
probability beside the round it judges and marks a verdict near 0.5 "ask a
person". It is a modifier, never an action. A successful judgment does not
change the exit code. A judgment refused before any call, with no questions
configured, or failed after the call exits 2, because the answer the user asked
for is missing. On such a failure the report is still printed on stdout, the
error message goes to stderr, and under `--json` stdout holds one object
`{"report": <the report object>, "error": "<message>"}`. It needs the same two consents as `--propose` (the key
variable and the flag itself), and `enabled = false` forbids it.

Exit codes, for the report (ruling R11):

| Code | Meaning |
|------|---------|
| 0 | No enforce-mode target is unmet (every advise result, and a met goal). |
| 1 | An enforce-mode target is not met. |
| 2 | No answer was possible: see below. |

Exit 2 covers: a config error (unknown key, bad value, no target declared), a
source path that is not a package directory, a file that does not parse, an
unreadable `pyproject.toml`. This is deliberate. Exit 1 must mean "the
question was answered and the answer is no". A crash or an unanswerable
question must not look the same, because an agent loops on exit 1. This
matches the design check, which exits 2 for invalid input or configuration
(`design/output.py` 33-52). It differs from the other gates, which exit 1
with `FAIL:` for a bad config (`docs/CONFIGURING.md` 118-122). The `goal`
entry catches any unexpected exception, logs it at ERROR with its traceback to
the diagnostic log, prints a one-line message on stderr (and the `{"error":
...}` object under `--json`), and exits 2. The other gates still end an
unexpected exception in Python's traceback and exit 1 (`__main__.py` 57-65);
`goal` differs because an agent loops on exit 1.

Other actions and modifiers:

| Invocation | 0 | 1 | 2 |
|------------|---|---|---|
| `--cause ID` | the cause is cleared: the id is well formed, names a declared check, and no gaps remain, whether or not the module still exists; or the cause exists and is reported | the cause exists and its target is enforce-mode and not met | the id is unknown: malformed or naming an undeclared check; or the answer was not possible |
| `--summary --since SHA` | the table was printed | an enforce-mode target is not met at the last commit | the SHA does not resolve, is not an ancestor of `HEAD`, or the scratch checkout failed |
| `--guide` | the prompt was printed | never | never |
| `--propose` | a plan was printed | no usable plan: the model call failed, or the reply did not parse within `attempts` | the request was invalid: key variable unset, advisor disabled by `enabled = false`, prompt over `max-prompt-bytes` |
| `--propose --dry-run-prompt` | the request body was printed and nothing was sent | never | the key variable is unset, the advisor is disabled, or the prompt is over `max-prompt-bytes` (the message gives the byte count and the limit, and the body is not printed) |
| `--judge` | the verdicts were printed; the report's own status is kept | the report's own status (an enforce-mode target is unmet) | no questions are configured ("no judgment configured"), the key variable is unset, `enabled = false`, or the model call failed; the report is printed, the error is on stderr, and under `--json` stdout is `{"report": ..., "error": ...}` |

Text output. An agent reads this text, so it is written as a prompt, not a
table. It states the goal, says where things stand in plain sentences, lists
the next fixes in order with a reason for each, and gives the steps and stop
rules. Every number and cause id appears in the text. The code is first
described by how far it is from the target; "met" is the rare end state, shown
only when it is true. This is the golden form for a fixture, not a measurement
of any repository. `--next N` sets how many fixes are listed (default 3);
`--all` lists every cause.

```text
Goal: bring this Python package to the target declared in the
[tool.oo-ratchet.goal] tables of pyproject.toml. A "gap" is one problem a
check found. The target says how many gaps each check may have.

Where you are: the goal is NOT MET. 9 gaps remain (tier 0: 4, tier 1: 3,
tier 2: 2). The layers check has 3 and the design check has 2; both are
enforced. Two advisory design
findings and 2 file metrics are also over their limits. Suppressions are at 19
of 19 allowed, which is fine.

Fix these next, in this order:
1. Three domain modules import oo_ratchet.source_set, an adapters module.
   Pass in what the importer needs, or move the importing code to the ring
   that owns it. Only when it must call out, put a Protocol in the
   application ring and implement it in an adapter. Clears 3 gaps in 3
   modules.
   (cause: layers:edge:domain:oo_ratchet.source_set)
2. oo_ratchet/layers/scan.py is over a size limit. Delete what nothing
   uses, then split what is left by what it does. Clears 1 gap.
   (cause: design:size-cap:oo_ratchet.layers.scan)
3. oo_ratchet/gate_options.py has an entry function that is too complex.
   Move the branching into the code that owns the data it tests: an
   existing class or a module function. Clears 1 gap.
   (cause: design:thick-entry:oo_ratchet.gate_options)
2 more causes are not shown; run with --all to list them.

Work on number 1 only. When it is done, run the repository's checks and this
command again.
Keep the change when all of these are true:
- Number 1 is cleared: this command with --cause and the cause id printed
  under it says so. A lower place in the list is not enough. Or the change
  is a trade: it removed a gap of a lower tier number and added gaps of a
  higher one.
- Of the tier counts above, the first one that changed went down.
- It added no more than the trade cap (5 here) of new gaps in the tiers
  after that one.
- No check that was within its allowance is now over it.
- The repository's checks pass.
Otherwise undo it and try another way. After three failed tries, or when the
only fix raises the count of a lower tier number, stop and ask a person.
If the change added gaps, say which in the commit message. When a check ends
below its allowance, set its allow in pyproject.toml to the new count in the
same commit; count every source the repository's gates scan. Never raise an
allow. Do not open a pull request.
```

The trade cap in the text is the configured `trade-cap`, not a literal 5. When
the goal is met and no check has a gap, the text says so in one sentence per
check and lists no fixes. A goal met within its allowances still owes the gaps
they cover: the text counts them and lists them as the fixes, and the exit code
stays 0.

JSON output, for programs (one object, keys sorted, byte-identical across runs
on the same tree). It carries the same facts as the text:

```json
{
  "version": 1,
  "met": false,
  "trade_cap": 5,
  "distance": {"total": 9, "tiers": {"0": 4, "1": 3, "2": 2}},
  "targets": [
    {"check": "layers", "mode": "enforce", "allow": 0, "count": 3,
     "excess": 3, "met": false, "reviewed": 0}
  ],
  "next": [{"id": "layers:edge:domain:oo_ratchet.source_set", "check": "layers",
            "tier": 0, "clears": 3, "modules": 3, "why": "...", "advice": "..."}],
  "causes": [{"id": "...", "gaps": [{"rule": "layer-edge", "module": "...",
              "symbol": "..."}]}]
}
```

A failure under `--json` is one object `{"error": "<message>"}` on stdout with
exit 2, as `cli.md` CLI-11 requires (lines 140-157); diagnostics go to the log
and stderr only. The one exception is a failed `--judge` after a successful
report: stdout holds one object `{"report": <the report object>, "error":
"<message>"}`, so the report is not lost and stdout still carries exactly one
JSON value.

Rejected alternatives.

- `oo-ratchet goal SRC` with actions as flags, matching today's five commands.
  The standard prefers noun-verb (CLI-2), allows no old spellings as aliases
  (CLI-3), and requires Jim to approve the command map (CLI-4). Under ruling
  R10 nothing argues for keeping the flag form; this is ruling R12.
- An `improve` verb on the tool (`oo-ratchet goal improve`). It would be a
  command that edits code. Improvement is the agent's work, started by the
  slash command.
- Exit 1 for crash and unmet alike. See above.
- A table as the default text. An agent has to turn a table into a plan; the
  prompt form hands it the plan.
- Printing the whole cause list by default. With hundreds of gaps this is the
  noise the brief wants to remove ("an agent does not have to choose among
  hundreds of findings").

## Design 5: the improve command and the session summary

Choice. `/oo-ratchet:improve` is a Claude Code slash command. It ships in an
`oo-ratchet` Claude Code plugin, because the team's plugin and naming standards
give every command the plugin's name as a prefix and allow no unprefixed
commands. The plugin is a thin wrapper. Its instructions are written by the
tool, not by the adopter's repository: the package ships them as a data file,
`src/oo_ratchet/goal/improve.md`, and `oo-ratchet goal guide` prints it. The
command file in the plugin tells the agent to run `oo-ratchet goal guide` and
follow it, so the instructions change with the installed version and cannot
drift from the command's flags. A new build unit creates the plugin (Unit 7).

The command takes `--rounds N`, a cap on how many causes get worked. The agent
keeps its own budget; the command adds the cap and the record. If `N` is not
given the agent asks the person how many rounds.

The prompt. It is written to stand alone: an agent that has seen nothing else
should be able to follow it. The text `goal guide` prints:

```text
You are a coding agent improving the architecture and design of a
Python package, one fix at a time, using the oo-ratchet tool.

GOAL
Move the package toward the target declared in the [tool.oo-ratchet.goal]
tables of its pyproject.toml. A target says, for each check, how many
problems ("gaps") are allowed. An allowance is debt, not a finish line: a
target met within its allowance still has work while it has gaps. Reaching zero
is rare. Ending the session with fewer gaps, and the allowance lowered to
match, is a good result.

BUDGET
Work for at most N rounds. N is given to you; if it is not, use 1 and say so
in one line. One round fixes one cause and ends in one commit.

CLEAN TREE
Before anything else, run: git status --porcelain --untracked-files=no
If it prints anything (an edit to a tracked file, staged or not), stop. Change
no file. Tell the person to use a clean worktree or to set their own changes
aside, then to run you again. A round discards and commits whole files, so it
must not start on someone's edits.

START
Before round 1, run: git rev-parse HEAD
Record the result as START. The final summary is measured from it.

EACH ROUND
1. Choose the cause. First run: oo-ratchet goal propose SOURCE_DIR
   The person's typing the improve command is the consent to this call. It
   asks the configured model what to do next from every finding and prints
   the next step, or the next few, with a plan. The summary ends with
   "Predicted impact on the score:", a guess, not a measurement. Do not try
   to prove it before you do the work. Take the first step of the plan.
   Code smells printed after the plan are unchecked advice: fix one only where
   it is in code that step already changes.
   If it exits 2 (no key, the advisor switched off, or a setting refused) or
   exits 1 with no usable plan, run instead: oo-ratchet goal show SOURCE_DIR
   --next 3
   It prints where the code stands and the next fixes in order. Take the
   first one. Either way, say in one line which of the two chose the cause.
2. Make the change its advice describes, and only that change. When the cause
   is the classes of a package, take the first one it lists, with its copies.
3. Record the new scores. For each of these files that exists in
   .punt-labs/oo-ratchet/, run its command:
     oo-baseline.json: oo-ratchet oo update --base-ref START SOURCE_DIR
     coupling-baseline.json:
       oo-ratchet coupling update --base-ref START SOURCE_DIR
     suppression-baseline.json:
       oo-ratchet suppressions update --base-ref START SOURCE_DIR
     layers-baseline.json: oo-ratchet layers update SOURCE_DIR
   A file still at the repository root under its old name
   (.oo-baseline.json, .oo-coupling-baseline.json, .suppression-baseline.json,
   .oo-layers-baseline.json) counts too: its update moves it into the
   directory. The commit stages both paths, the old one's removal and the new
   file; a revert restores the old one and deletes the new.
   An update records what improved and refuses what got worse. It never
   records more than check accepts against the same base; for suppressions
   that can be higher than a stale total in the baseline file.
   Skip a gate with no file: this session does not start one. A
   refusal (exit 1) counts as a failed check.
   Then run: oo-ratchet design check SOURCE_DIR --base-ref START
   It compares the whole session with START, as CI compares the whole
   branch. Exit 1 means the session added a finding CI rejects, even when
   the repository's own design check, which may compare with the last
   commit only, passes. It counts as a failed check. When the repository's
   gates scan more sources than SOURCE_DIR, run it for each of them as well.
   Then run the repository's own checks, then run oo-ratchet goal show
   again.
4. Decide whether to keep the change. Keep it only if all of these hold:
   - the cause you selected is cleared; or, when it is the classes of a
     package (its id holds small-classes), it lists fewer classes than
     before; or the change is a trade (it removed a higher-level gap and
     added lower-level gaps);
   - compared from the highest level (Tier 0) down to the lowest (Tier 2),
     the first level whose count changed went down;
   - count the new gaps your change added at levels below that one, in every
     case, whether or not the cause cleared: they must not exceed the trade
     cap the goal command reports (5 unless the repository sets another
     number);
   - no check that was within its allow before the change is over it now;
   - oo-ratchet design check SOURCE_DIR --base-ref START exits 0, and so
     does the one for each other source step 3 ran it for;
   - the repository's own checks pass.
   Otherwise revert it, with the baseline and audit files step 3 rewrote.
5. If you keep it, lower the allowance: for each check whose gap count is now
   below the allow of its [tool.oo-ratchet.goal] table, set allow to that count
   in pyproject.toml. Never raise one. The counts must cover every source the
   repository's gates scan (the configured roots, or what its Makefile or CI
   passes). If SOURCE_DIR is narrower than that, lower nothing: the counts are
   partial. Then commit the change, with
   pyproject.toml and the baseline and audit files step 3 rewrote. Say in
   the message which cause you fixed and, if the change traded one problem
   for others, what it traded.
   If you do not keep it, revert it and try another way. If the same cause
   fails three tries, stop and ask a person.
6. Start the next round.

RULES
- Work from the large structure to the details.
- Prefer the fix that leaves less code: delete, inline or merge before you add
  a class, a Protocol or a module.
- Do not clear a gap by adding a class with no state of its own, or a class
  that only carries another class's fields. Put the code in the class that
  owns the data, or write a module function.
- The only edits to the [tool.oo-ratchet.goal] tables are step 5's lowering
  of an allow to the count reached, and a reviewed record as the rule on
  design-advisory findings below describes. Never raise an allow, and never
  change a mode or remove a table.
- Never edit a baseline or audit file by hand, and never run relax or
  rebaseline. Only the updates of step 3 write them.
- Never add a suppression comment to hide a finding.
- A finding of the design-advisory check above Tier 0 is a judgement call,
  not a defect. (domain-io is Tier 0: always fix it.)
  oo-ratchet design list prints, under each rule, the code smell it reports
  and when to leave it. When the code is right as it is, leave the finding:
  add a record to the reviewed list of [tool.oo-ratchet.goal.design-advisory]
  with its rule, path (the file, relative to the folder of pyproject.toml),
  symbol and your reason, say so in your reply and in the commit message, and
  run goal show again for the next cause. A recorded
  finding is not counted or ranked. Do not add a class with no behavior to
  clear one.
- Never open a pull request during the session.
- The advisor only plans. If a step of its plan would break a rule above (an
  edit to a goal table, a hand edit or loosening of a baseline or audit file,
  or a suppression comment), skip that step and use the next fix the ranking
  lists.

STOP AND ASK A PERSON WHEN
- the same cause has failed three times,
- the only fix raises the count of a lower tier number, or
- the target itself looks wrong.

IF A COMMAND FAILS
oo-ratchet exits 2 when it could not answer (bad config, a file that does
not parse). Read its message and fix that problem. Do not guess.
Exit 1 from oo-ratchet goal show means it answered and an enforce-mode
target is not yet met. That is not a failure; keep working. Only exit 2
means it could not answer.

WHEN YOU STOP, REPLY WITH
- Why you stopped: no gaps left, rounds used up, or a person is needed (and
  what you need). A met target with allowed gaps is not a reason to stop.
- A table with one row per kept round: the cause and the counts by level
  after the round. oo-ratchet goal summary SOURCE_DIR --since START prints it
  from git.
- A list of the reverted rounds: the cause and why you reverted it.
- The net change from the first round to the last.
- Each trade you made and what it exchanged.
```

The loop, in order:

1. Run `oo-ratchet goal show <src> --next 3`. If no check has a gap, stop and say
   so; a goal met within its allowances still has fixes.
2. Take the first fix. Remember its cause id: that is the intention. Keep
   working on it until `oo-ratchet goal show <src> --cause <id>` reports it cleared (the
   id is well formed and no gaps remain, even if the refactor deleted the
   module) or three attempts have failed. The
   tool keeps no record of attempts, so `--next` offers the same cause again
   after a failure; the agent counts the three tries and then stops and asks a
   person.
3. Make the change the advice describes. If the advisor is available,
   `--propose` may supply a step-by-step plan (Design 8); the agent
   follows it and makes the change itself.
4. Run the repository's own checks. Run `goal show` again. Keep the change only
   if the selected cause is cleared or the change is a trade, the accept test
   of Design 2 passes (the first tier whose total changed went down, and the
   new lower-tier gaps are within the trade cap, counted whether or not the
   cause cleared), and the repository's own checks pass. Otherwise revert.
5. Lower each `allow` that is above the count reached, counted over every source
   the repository's gates scan, then commit one cause per commit, naming any
   trade. A session on a narrower source lowers nothing: its counts are partial.
   Never open a pull request: a pull request costs too much time inside the
   loop. A person can open one pull request after the loop stops, from the
   session's commits.
6. Repeat until no gaps are left, the rounds are used up, or a person is
   needed. Stop and ask a person when one cause has failed three attempts, and
   at a real design fork: the only fix makes a higher-priority count worse, or
   the target itself looks wrong. Lowering an `allow` to the count reached is the
   one edit to `[tool.oo-ratchet.goal]`; never hand-edit a baseline or an audit
   file.

The loop ends in one of three ways, and the summary names which: no gaps were
left, the rounds were used up, or a person was needed.

The session summary. At the end the tool prints how the code moved: the counts
per check and tier after each kept round, which cause each commit worked, the
net change, and any trades. A reverted round leaves no commit, so git holds no
record of it. The agent lists its reverted rounds (cause and the reason) in its
final reply, from its own notes; the tool does not derive them. The source is git, because
the design has no state file. `oo-ratchet goal summary <src> --since SHA` measures
the tree at the starting commit and at each later commit in a scratch checkout
(the same mechanism as the design check's `--base-ref` scan). Each round is one
commit, so the table can be checked against history. Alternatives: counts the
agent carries itself, or a log the tool writes, which breaks the no-state-file rule
(ruling R16).

Rejected alternatives.

- A per-repository stub command (`.claude/commands/improve.md` in each
  adopter). It carries no plugin prefix, so it breaks the naming standard, and
  every adopter must install and update it.
- An MCP tool. Projection rules (`cli.md` CLI-9) are about product
  capabilities; "improve" is an instruction to an agent, not a capability.
- Writing the instructions into each adopter's `CLAUDE.md`. The standard
  forbids a tool managing text inside `CLAUDE.md` (`tool-enable-disable.md`
  2.1).

## Design 6: causes and the next-step ranking

Choice. Gaps are grouped into causes by fixed rules and ranked by a fixed key.
No model takes part, so the output is deterministic and testable. Identity is
derived from gap keys, never from line numbers, so an id survives edits that do
not change the cause.

| Gaps | Grouped by | Cause id |
|------|-----------|----------|
| `layer-edge` | importing (source) ring and imported (target) module | `layers:edge:<source ring>:<target module>` |
| `io-edge` | importing module | `layers:io:<module>` |
| `unassigned-module`, unresolvable imports | the module's parent package | `layers:unassigned:<package>` |
| `unmatched-layer` | the layer name | `layers:layer:<name>` |
| design rule gaps | rule and module | `design:<rule>:<module>` |
| `data-clump` | the shared name set in `detail` | `design:data-clump:<first 8 hex of sha256(detail)>` |
| `oo` and `coupling` metrics | file | `oo:<path>`, `coupling:<path>` |
| `suppressions` | file | `suppressions:<path>` |

Ranking key, ascending, all parts total so equal keys cannot occur:

1. mode: causes of enforce-mode targets before advise-mode ones (what blocks a
   build comes first);
2. tier of the cause's worst gap, lowest first (Tier 0 before 1 before 2, the
   order of the base-commit verdict, `DESIGN.md` 256-264);
3. gaps cleared, most first (greedy yield);
4. distinct modules touched, fewest first (cheapest first);
5. the id string.

Why: this is means-ends analysis. The difference that blocks the most
important target comes first, then the largest difference, then the cheapest
remedy. Only the first two parts encode policy; parts 3 to 5 make the order
total. The ordering is a swappable part: a `Ranker` in the domain ring holds
it, and no new port is needed. Eval suites can later run alternative rankings
on the same repository, agent and round budget, and compare gaps cleared per
round, reverted rounds, trades and cost per gap cleared. The first comparison is
against the current five-step order.

Advice. `Remedies` is a table from rule to a fixed sentence, reusing text the
tool already prints, such as the domain purity message "move the IO behind a
port in the application layer, implemented in an adapter" (`docs/CONFIGURING.md`
333, 397). It has no model and no network.

Rejected alternatives.

- Ranking by size alone. It ignores tier and would send an agent to 40
  `primitive-params` findings while a layer violation fails CI.
- A learned or LLM ranking. It is not reproducible and cannot be a golden
  test, and the answer to "what next" must not depend on a model's opinion
  (the model proposes, the tool decides).
- Dependency-aware ordering (fix IO edges first because moving a module changes
  other edges). No reliable model of those cascades exists today. The agent
  re-measures after every step, so a cascade corrects itself; revisit with
  evidence from the worked example.
- A persisted plan. It adds a state file and goes stale on the first edit.

## Design 7: the planner Protocol

Choice. The planner is a `Protocol` in the application ring. It turns the
cause the ranking chose into a step. A model-free default and a model-backed
implementation both satisfy it:

```python
class Planner(Protocol):
    def plan(self, cause: Cause, snapshot: Snapshot) -> Step: ...

@dataclass(frozen=True, slots=True)
class Step:
    cause: Cause
    advice: str                  # from Remedies; always present
    plan: Plan | None            # None from the default planner
    clears: tuple[GapKey, ...]   # the delete list: gaps the step must remove
```

- `DefaultPlanner` (application ring): returns the step with `Remedies` advice
  and no plan. This is what runs with no configuration.
- `ModelPlanner` (application ring): holds a `TextModel` port, builds the prompt
  from the cause and the cause's files, calls the model, parses the reply into a
  `Plan`. It contains no network code, so a fake `TextModel` tests it.

The ranking is not part of the planner. `Ranking` is domain logic over gaps
and runs before any planner. The planner decides how to fix a chosen cause,
never which cause. That keeps "what is the next step" deterministic even when
the model is on.

The ports the application ring owns (all `Protocol`s, in `goalports.py`):

```python
class Gauge(Protocol):
    check: str
    def read(self) -> tuple[Gap, ...]: ...

class GaugeSet(Protocol):
    def at(self, root: Path) -> tuple[Gauge, ...]: ...   # the same gauges over another tree

class TextModel(Protocol):
    """The advisor's whole need from a model: give it a prompt, get text back."""
    def complete(self, prompt: str) -> str: ...      # raises ModelError

class Judge(Protocol):
    """Evaluates a result with named questions (Design 8, "Judging results")."""
    def decide(self, text: str, questions: Sequence[Question]) -> Verdicts: ...  # raises ModelError

class SourceFiles(Protocol):
    """Reads the files a cause names, applying the `exclude` globs and a byte cap."""
    def read(self, paths: Sequence[str], max_bytes: int) -> Mapping[str, str]: ...

class Scratch(Protocol):
    """A throwaway checkout of one commit, for `goal summary`."""
    @property
    def root(self) -> Path: ...

class ScratchTree(Protocol):
    def open(self, ref: str) -> ContextManager[Scratch]: ...   # detached checkout of ref

class EventSink(Protocol):
    def proposal(self, outcome: str, duration_ms: float, steps: int) -> None: ...
    def judgment(self, outcome: str, kind: str, duration_ms: float, input_bytes: int, questions: int) -> None: ...
```

Rejected alternatives.

- A planner that also ranks. It would let a model choose what the goal is.
- Putting `ModelPlanner` in the adapters ring. It does no input or output once
  `TextModel` is a port, and the prompt and reply parsing are logic worth unit
  tests in the same place as the other application code.
- One `Planner` per check. The causes differ by check but the planner's job is
  the same; the difference is data in `Remedies` and in the prompt.

## Design 8: the LLM adapter

### What the study found

DSPy: not used in the workspace. Searched, with these exact scopes:

- Case-insensitive `dspy` in every `*.py`, `*.toml`, `*.lock`, `*.md` and
  `*.txt` file under `/home/jfreeman/Coding/punt-labs`, excluding `.venv`,
  `node_modules`, `.git` and `.tmp`: no match in any repository directory of the workspace,
  including `langlearn`, `langlearn-anki`, `langlearn-types`,
  `langlearn-imagegen` and `langlearn-tts`.
- Their `uv.lock` files (`langlearn` 2043 lines and 115 packages,
  `langlearn-anki` 1163 lines, `langlearn-types` 362 lines): no match.
- Git history of the three named repositories on every ref
  (`git log --all -S dspy` and `git log --all -i -G dspy`): no commit mentions it. Each has only `main`
  and `origin/main`; there are no other branches to hold a different manifest.
- The `.venv` directories of those three repositories: no path named `dspy` to depth 4.

Not searched: repositories not checked out in this workspace, and the remote
state of any branch not fetched locally. The brief's statement stands:
DSPy was not found. If Jim remembers DSPy from somewhere, it is outside these
working trees.

What was found instead, and what it shows:

- `langlearn-types` defines one `Protocol` per capability with frozen request
  and result dataclasses: `PromptGenerator` (`protocols.py` line 28),
  `ImageProvider` (35), `AudioProvider`, `Evaluator`. No LLM chat client.
- `langlearn-imagegen/providers/__init__.py` holds a registry
  `PROVIDER_REGISTRY: dict[str, ProviderFactory]` with lazy factories "to avoid
  importing SDKs unless needed" (lines 11-22). `providers/openai.py` wraps the
  OpenAI Python SDK (`from openai import OpenAI`, line 11) behind the
  `ImageProvider` Protocol. `langlearn-imagegen/pyproject.toml` lines 12-19
  depend on `openai>=1.0.0` and `httpx`; `langlearn-tts` lists `openai`.
  So the Punt Labs pattern is: Protocol, provider id, registry, SDK imported
  lazily inside the adapter. This design takes the Protocol and drops the
  registry, because it has one provider, and drops the lazy import (ruling R13).
- `cryptd/internal/inference/client.go` is an OpenAI-compatible chat client
  in Go, 188 lines. Shape worth keeping: a `Message` of role and content
  (lines 22-32), `Options` of temperature and max tokens (35-41), a base URL,
  model and API key sent as a bearer header (43-49, 143), a default 10 s
  timeout (83), a 1 MiB response cap (152-159), an error that carries the
  status and the first 200 characters of the body (109-119, 162), and "callers
  own JSON parsing" (the client returns the reply text, line 121). Not worth keeping: the
  key lives in the client struct as a plain field, and it has no retry or
  logging, which Python code here must add under the logging standard.

### Choice: the OpenAI SDK, behind two narrow ports

Choice. The advisor's adapters are written directly against the OpenAI Python SDK, one adapter
per port, and does not abstract the whole API. Layers and Clean Architecture
hold. The application ring owns two small Protocols that hold only what the
tool needs:

- `TextModel.complete(prompt) -> text`, for the advisor. Its adapter,
  `OpenAiText` in the adapters ring, calls the Responses API
  (`client.responses.create`).
- `Judge.decide(text, questions) -> Verdicts`, for evaluating results. Its
  adapter, `OpenAiDecisions`, calls the Decisions API
  (`client.decisions.create`). The advisor does not use it at first (see
  "Judging results").

Everything OpenAI-specific stays in the adapters: the SDK import, request
parameters, model profiles, retries and error mapping to `ModelError`, a domain
error that carries a status and a short reason, never a response body. There is
no provider registry and there are no provider-neutral chat types: a
`ChatRequest`, `ChatReply` and message list would model an API the advisor does
not use. Another provider follows later as another adapter behind the same
`TextModel`; nothing above the port changes.

The SDK is a plain dependency of oo-ratchet (ruling R13), declared in
`dependencies` in `pyproject.toml`. The adapters import it at module level.
That import is allowed in the adapters only; the domain and application rings
never import it, so the ring rules are unchanged. The base install grows from
one dependency (`punt-observe`, `pyproject.toml` line 9) to include the SDK and
its tree (httpx2, pydantic, anyio and more). The cost is paid once: vox, quarry,
lux, z-spec and punt-kit, which install oo-ratchet, install the SDK too.

| Option | Dependency weight | Testability | Verdict |
|--------|-------------------|-------------|---------|
| OpenAI SDK, plain dependency | adds `openai` and its tree to every install | fake the port in unit tests; the adapter is tested against a fake SDK client class | chosen |
| Plain HTTP (`http.client`) | none | a loopback test server | rejected: it re-implements retries, error types and request shapes the SDK keeps current, for both endpoints |
| DSPy | a large tree for prompt compilation and optimisation | hard; optimisation is nondeterministic by design | rejected: not used anywhere in the workspace, and the jobs here need either one fixed prompt with a strict parser (plans) or OpenAI's own Decisions API (judgments), both through the OpenAI SDK |

Cost to reverse: one module per port. Everything above the ports is unchanged.

Endpoint choice. OpenAI recommends its Responses API for new projects, so
`OpenAiText` uses it. Chat Completions is the lingua franca of
OpenAI-compatible servers such as llama.cpp and ollama (`cryptd` targets them
with that call). A server of that kind is a second adapter behind `TextModel`,
`OpenAiChatCompletions`, built when someone needs it; the same SDK reaches it
through a base URL. It is not in the first build. The Responses API points
are confirmed by the live test below.

Live test results (`tests/goal/test_openai_live.py`, api.openai.com, 2026-11-29),
probed on `gpt-6.1-terra`, `gpt-6.2-sol`, `gpt-6.2-astra` and `gpt-6-luna`:

| Fact | Result |
|------|--------|
| `store: false` accepted on the Responses API | verified: accepted on all four; the reply completed with text |
| the tier ids exist | verified: all four exist; they are aliases, since no dated snapshot is in the account's model list |
| `temperature` accepted | verified: rejected with a 400 on all four |
| `text.format = json_object` accepted | verified: accepted on all four |
| `text.format = json_object` needs JSON in the prompt | verified: a prompt that does not mention JSON gets a 400 `invalid_request_error`; a prompt that mentions it is accepted |
| tiers are models or an effort setting | verified: tiers are models, and `reasoning.effort` low, medium and high is accepted on all four as a second setting |
| `client.decisions.create` answers as documented, and whether it retains requests | not probed; Unit 14 confirms |

A reasoning model spends output tokens on hidden reasoning before it writes
text: a 64-token cap returned status `incomplete` and an empty reply on a reasoning model,
so the probe allows 2048. The tier ids are aliases, so the tool records the model id
each run used (Unit 16).

Request rules for `OpenAiText` (each is a test):

1. Every request sets `store: false`. OpenAI stores Responses by default, and
   this tool sends source code.
2. `temperature` and `response_format` are optional per model. A small
   `ModelProfile` table in the adapter records, per model id, which parameters
   the model accepts. A parameter the profile does not list is not sent. The
   table records `gpt-6.1-terra`, `gpt-6.2-sol` and `gpt-6.2-astra` as rejecting
   `temperature` and accepting `response_format`, so no request sends
   `temperature`. JSON output is a separate, explicit setting,
   `OpenAiSettings.json_output` (default false). Only when it is true and the
   profile accepts `response_format` does the request carry
   `text.format = json_object`, and then the prompt must mention JSON, or the
   adapter refuses it with `json_mode_needs_json_prompt` before any request.
   The advisor sets it, because its prompt demands one JSON object (Unit 12). An
   unknown model uses the default profile, which sends neither. The parser is
   strict, so determinism comes from the strict parser and the loop's accept
   test, not from sampling parameters.
3. The key is read when the request is sent and held in a private field whose
   `repr` is masked.

### Judging results (the Decisions API)

Some questions are not "plan this change" but a judgment with a fixed set of
answers. OpenAI's Decisions API is built for these
(<https://developers.openai.com/api/docs/guides/decisions>). It is a separate
endpoint from the Responses API: `POST /v1/decisions`, called from the same SDK
as `client.decisions.create(model, input, questions)`. The guide says it is
generally available and about ten times faster than the Responses API. It
supports one model, `gpt-6-luna`, and charges $0.10 per million input tokens
with no charge for output.

A request carries the text to judge and up to 400 named questions. Each
question has one of three types. The domain's `Question` uses port-neutral
kinds, `yes/no`, `pick one` and `rate`, and the `OpenAiDecisions` adapter maps
them to the endpoint's `predicate`, `choice` and `score`:

- `predicate` (domain kind `yes/no`): a condition; it returns a probability from 0 to 1.
- `choice` (domain kind `pick one`): picks one of the options you supply; it
  returns the probability of each plus a confidence.
- `score` (domain kind `rate`): rates against 2 to 10 ordered levels you
  describe; it returns a probability-weighted score plus a confidence.

The advisor does not use it at first. It is for evaluating results, after the
implementing agent or a person has made a change (rulings R8 and R20). The
advisor only plans, so it never makes the edits the Judge evaluates. Its first use is not chosen
(ruling R19). Examples of questions it could answer: did this change keep the
code's behavior (predicate), is the new class's name accurate (predicate),
which cause does a remaining finding belong to (choice), how clear is the new
docstring (score). The guide's own advice fits: set thresholds from labeled
examples, include an "other" choice and send those to a person, and use
separate requests for dependent questions. The guide does not describe grading
model output; that use is this design's inference.

The `Judge` port is separate from `TextModel`: different request shape, and a
different failure meaning (a probability, not text). Its adapter is coded
directly against `client.decisions.create` and uses the same SDK, so
it adds no dependency. The setting for its model is a fixed model name,
`gpt-6-luna`, not a tier, because the guide supports only that one. Sending a
diff to it is egress of source code and needs the same consent as the advisor:
the API key variable and the explicit `--judge` flag on that run
(Design 4). `enabled = false` forbids it, and a plain `goal` run never calls
it. Whether the endpoint
retains requests is not stated in the guide; the adapter's integration test
confirms it before any use is wired. DSPy has a similar experimental
feature, and it is not needed once OpenAI offers this one.

### Purpose, roles and the model setting

The advisor exists so that the main agent can be a cheaper, more mechanical
model. A strong model does the planning: it works out the steps for one
cause. The cheaper agent that runs the loop does the implementing. The tool
prints the plan and writes no files. The change the agent makes is checked the
usual way: the repository's own checks and the accept test of Design 2. The tool configures only the advisor's model. The implementing agent
is whichever agent runs the loop, and its model is the user's own choice.

Two hypotheses justify the advisor:

1. Cost. A strong planner plus a cheaper implementer costs less overall than
   the strong model working alone.
2. Fewer human interventions. The advisor reduces the human direction and
   course correction a session needs.

The `model` setting takes a tier (`low`, `medium`, `high`) or an exact model
id (ruling R15). The tool maps each tier to a current model id in one small table,
`MODEL_TIERS`, in `core/adapters/openaitext.py` beside `ModelProfile`, because
the ids are OpenAI-specific. Each release updates the table, so the tier is the
stable contract and a retired model name does not break a first run.
The table maps `low` to `gpt-6.1-terra`, `medium` to `gpt-6.2-sol` and `high` to
`gpt-6.2-astra`; the default model is therefore `gpt-6.2-astra`.
Resolution, by `ModelChoice` in the same module: the `model` value in config,
whether a tier or an exact id; else the environment variable `OO_RATCHET_MODEL`
(also a tier or an id); else the default tier, `high`, because the advisor is
the strong planning model. A tier from config is mapped through `MODEL_TIERS`,
as is a tier from the environment. The tiers are models, and reasoning effort
is a separate setting (ruling R15): the tool has two independent settings,
`model` and `effort`. Unit 12 adds `effort` to `[tool.oo-ratchet.goal.llm]`.

What the advisor hands the cheaper agent is a step-by-step plan (ruling R17).
The tool prints it and writes no files. It does not verify the plan: only the
change the agent makes is measured.

### What the model is asked to do

The model gets one cause, not the goal. The prompt holds: the cause's gaps
(rule, module, symbol), the `Remedies` advice, the text of the files named by
those gaps (read through `SourceFiles`, capped, with `exclude` globs applied),
the ring table, and an instruction to reply with one JSON object
`{"steps": [{"file": "<path>", "change": "<what to change>", "why": "<reason>"}],
"summary": "<what the steps do, then 'Predicted impact on the score:' a guess at
which problems they clear and how the tier counts should move; a prediction, not
a measurement>"}` and nothing else. The prediction is not checked. Request parameters follow the
model's profile (see "Request rules"). The tool parses the reply and prints it
as a numbered list the agent can follow. A plan is advice, so the model never
returns file contents or a diff.

Settings (all in `[tool.oo-ratchet.goal.llm]`, every one with a default, so a
first run needs only the API key variable and `--propose`; the table itself may
be absent):

| Key | Default | Meaning |
|-----|---------|---------|
| `enabled` | `true` | `false` forbids the advisor and `--judge` in this repository (ruling R14): no call can happen and `--propose` exits 2 |
| `model` | `"high"` | a tier (`low`, `medium`, `high`) or an exact model id; see "Purpose, roles and the model setting" |
| `api-key-env` | `"OPENAI_API_KEY"` | the name of the environment variable holding the key; the key itself is never in a file |
| `timeout-seconds` | 60 | per request |
| `max-prompt-bytes` | 60000 | refuse to send more |
| `max-reply-bytes` | 1048576 | cap on the reply text the tool will parse, as `cryptd` |
| `max-steps` | 12 | steps a plan may hold |
| `attempts` | 2 | calls for one cause, retrying only an unparseable reply |
| `exclude` | `["**/.env*", "**/*.pem", "**/*.key", "**/*secret*"]` | files never sent |

The base URL is not a repository setting (ruling R14). It is read from the environment
variable `OO_RATCHET_LLM_BASE_URL`, default `https://api.openai.com/v1`, and the
adapter always passes it to the SDK explicitly. A setting in a repository file
could be changed by a pull request to send the API key and the source to
another host; an environment variable is the user's own.

### Opt-in and egress: two steps

Ruling R14 sets the opt-in.

No source leaves the machine unless both hold:

1. the key variable named by `api-key-env` (`OPENAI_API_KEY` by default) is set
   in the environment;
2. the user (or the agent) passes `--propose` on that run.

There is no per-repository switch to turn on. A repository that wants to forbid
the advisor sets `enabled = false`, and `--propose` then exits 2 before any
network use. The base URL comes only from the environment. A plain `goal` run
never opens a socket.

`oo-ratchet goal --propose --dry-run-prompt` prints the exact request body and
its byte count and sends nothing, so the user sees what would leave. `--judge`
needs the same key variable, and `enabled = false` forbids it too.

### The plan loop (fails closed)

`Proposals.run(cause)` in the application ring:

1. Build the prompt. Refuse (exit 2) if it is over `max-prompt-bytes`.
2. Call the planner. Reject a reply that is not UTF-8, not valid JSON, has no
   `steps` key, holds more than `max-steps` steps, or names a path outside the
   repository.
3. Retry only an unparseable reply, while `attempts` remain.
4. Print the plan, or the reason there is none. The tool writes no files, needs
   no clean work tree, opens no scratch checkout and never commits.

Every unexpected condition (HTTP error, timeout, oversize reply, invalid JSON)
is a rejection with a named reason, never a plan. The tool does not verify a
plan. The agent carries it out, and its change is checked the usual way: the
repository's own checks and the accept test of Design 2. The scratch checkout
is used only by `goal summary`.

### Logging and telemetry

Logging follows `logging.md` and `python-logging.md`. The module logger is
`logging.getLogger(__name__)` (PY-LOG-2); the diagnostic file and redaction are
the existing `configure_diagnostic_log` and `punt-observe`.

| Standard | What the adapter does |
|----------|-----------------------|
| LOG-2: never log prompts, source, keys | Logs counts and sizes only: provider, model name, prompt bytes, files named, reply bytes, status code, and the `store: false` setting. The prompt, the file text and the reply text are never passed to a logger. |
| LOG-3, LOG-13: decisions and boundary crosses, symmetric outcomes | One INFO line per call at the boundary ("Asked openai for a plan for 1 cause: 4 files, 18432 bytes") and one for the result ("Plan produced" or "Plan rejected: outside-repo"). |
| LOG-14: escape untrusted values | Provider error text is logged with `%r` after taking only the status and the `error.type` token; the body is never logged. An OpenAI 401 body can echo a partial key, so the body is not trusted. |
| LOG-15: security events at WARNING | A key variable that is unset, and a plan that names a path outside the repository, log at WARNING with the reason kind only. |
| LOG-6: final-record redaction | Provided by `punt-observe`; it masks bare credentials. The adapter also never gives it one: the key is read when the request is sent and held in a private field whose `repr` is masked. |

Telemetry follows `telemetry.md` through `punt_observe.telemetry` only (TEL-2).
The `goal` command's usage event (`oo-ratchet.cli.goal`, schema 1: `outcome`
and `duration_ms`) comes for free from `GATES`. The advisor adds one event,
`oo-ratchet.goal.proposal` schema 1, an allowlist of typed attributes (TEL-3):
`outcome` as a closed enum (`planned`, `rejected-path`, `rejected-reply`,
`model-error`), `provider` as a closed enum (`openai`), `duration_ms`,
`steps` (a count). No path, no prompt, no model name (free text,
TEL-4). `--judge` adds a second event, `oo-ratchet.goal.judgment` schema 1:
`outcome` as a closed enum (`answered`, `ask-a-person`, `model-error`),
`provider` (`openai`), `kind` as a closed enum (`yes/no`, `pick one`, `rate`),
`duration_ms`, `input_bytes` (a size) and `questions` (a count). `usage.py`
takes the extra schemas through its constructor; the entry passes an
`EventSink` implemented in the adapters ring to `Proposals` and to the judge
call site.
Telemetry failure never changes the result (TEL-10); off switches are the
existing ones (TEL-9).

### Residual risks of the advisor

- A model-written plan can be wrong or can steer the agent badly. The design
  narrows this (a strict parser, no file written by the tool)
  but does not remove it. The agent's change is checked by the repository's own
  checks and the accept test, and the existing review process (agent review
  plus Devin, `docs/WORKFLOW.md`) stays the gate. State this in the guide.
- Source files can contain a secret in ordinary code; `exclude` globs match by
  name only. `--dry-run-prompt` is the user's check.
- Source comments can try to steer the model. The model's reply is data (a list
  of steps), it cannot run anything, and the deterministic tests decide.

## Ring placement and the repo's own gates

New modules, with the ring each belongs to under `[tool.oo-ratchet.layers]`
(`pyproject.toml` lines 109-186). Core modules sit under `core/` and are named
so no existing pattern claims them first: patterns such as `*.report`, `*.apply`
or `*.config` span dots and win over `domain` (the A2 rule,
`docs/clean-architecture-plan.md` 187-189).

| Module | Ring | Holds |
|--------|------|-------|
| `core/domain/goalspec.py` | domain | `GoalSpec`, `Target`, `Mode`, `LlmSpec`, `GoalConfigError`, `GoalSpec.from_table` |
| `core/domain/gaps.py` | domain | `Gap`, `GapKey` |
| `core/domain/distance.py` | domain | `Distance`, `improves(before, trade_cap)`, `met`, tier totals |
| `core/domain/causes.py` | domain | `Cause`, `Causes.group` (the grouping table) |
| `core/domain/ranking.py` | domain | `Ranker`, `Ranking`, the ranking key |
| `core/domain/remedies.py` | domain | `Remedies`, the rule to advice table |
| `core/domain/plans.py` | domain | `Plan`, `PlanStep`, `PlanLimits`, `PlanRefusal` (path and size rules) |
| `core/domain/modelerror.py` | domain | `ModelError` (status and short reason, never a body) |
| `core/domain/judgments.py` | domain | `Question` (kinds `yes/no`, `pick one`, `rate`; the adapter maps them to `predicate`, `choice`, `score`), `Verdicts` |
| `core/application/goalports.py` | application | the Protocols in Design 7 |
| `core/application/modelports.py` | application | `TextModel` and `SourceFiles` (the advisor's ports, apart from `goalports.py` so the gauge ports stay unchanged) |
| `core/application/goalplanner.py` | application | `Planner`, `Step`, `DefaultPlanner` |
| `core/application/modelplanner.py` | application | `_Prompt`: builds the prompt text and its byte count |
| `core/application/modelplanner.py` | application | `ModelPlanner` over `TextModel` |
| `core/application/proposals.py` | application | `Proposals`: the plan loop |
| `core/application/goalsummary.py` | application | `goal_summary`: measures the tree at a starting commit and at each later commit through `ScratchTree` and `GaugeSet` |
| `core/application/goalguard.py` | application | `guard_goal`: compares the goal tables at the merge base with the working tree |
| `core/adapters/goalsettings.py` | adapters | reads `[tool.oo-ratchet.goal]` through `pyproject_table` into `GoalSpec` |
| `core/adapters/goalfixes.py` | adapters | `_GoalView`: text and JSON rendering |
| `core/adapters/openaitext.py` | adapters | `OpenAiText`: `TextModel` over the OpenAI SDK's Responses API; `ModelProfile`, `MODEL_TIERS`, `ModelChoice` and the `OO_RATCHET_MODEL` lookup |
| `core/adapters/openaidecisions.py` | adapters | `OpenAiDecisions`: `Judge` over `client.decisions.create` |
| `core/adapters/sourcefiles.py` | adapters | `SourceFiles`: reads the files a cause names, applies `exclude` and the byte cap |
| `core/adapters/scratchtree.py` | adapters | `GitScratchTree`: a detached checkout of one commit for `goal summary` |
| `core/adapters/goalevents.py` | adapters | `EventSink` over `punt_observe.telemetry` |
| `goal/__init__.py` | entry | the package docstring only; the exact name `oo_ratchet.goal` is a row of the `entry` layer |
| `goal/cli.py` | entry | `SPEC`, `GoalRun`, `main` (matches `oo_ratchet.*.cli`) |
| `goal/gateinput.py` | adapters | `LayersGauge`, `DesignGauge` and `SuppressionsGauge` (matches `oo_ratchet.*.gateinput`) |
| `goal/gaugeset.py` | adapters | `GaugeSet`: `gauges()` returns each declared target with its gauge, `standings()` measures them, and `standings_in(checkout)` measures them in a scratch checkout with gap identities free of its path. Listed by name in the `adapters` layer |
| `goal/metricscan.py` | adapters | `ScannedSources` is the selected sources as the gauges need them: `metric_gauges()` builds the declared oo and coupling gauges, `root()` is the shallower of the source's git top level and its goal project, and `require_complete()` and `require_tokenizable()` refuse a selection a scan would only half see. `metric_gauges()` starts no git process unless an oo or coupling target is declared, and raises `UnscannableSourceError` (exit 2) for a selection with no Python file or a directory that cannot be listed. Listed by name in the `adapters` layer |
| `goal/metricgauge.py` | adapters | `MetricGauge`, `OoGauge` and `CouplingGauge`: the per-file metric checks. Listed by name in the `adapters` layer, because the `*.gateinput` pattern claims one module. A file that does not parse raises `UnscannableSourceError`, defined in `goal/metricgauge.py` and re-exported from `goal/gateinput.py`, exit 2. The root for scoring and for `[tool.oo-ratchet.coupling]` is the gates' root: the git top level of the working directory, else the working directory |
| `goal/improve.md` | data | the slash command's prompt, printed by `goal guide` |

Why the gauges are in `goal/`, not `core/`: they call `design.scan`,
`layers.scan` and the gate inputs, and `core` may not import `design`
(`tests/test_gate_boundaries.py` 65-76). Each gate's `gateinput.py` already
plays this role for its gate (`coupling/gateinput.py`); `goal/gateinput.py`
follows that pattern.

Edits to existing modules: `gates.py` (one entry), `__main__.py` (usage text),
`gate_options.py` (nine fields and the goal `GateSpec`), `usage.py` (accept extra
schemas), `core/domain/findings.py` and `design/shadow_keys.py` (move `TIER0`),
`pyproject.toml` (one row, `"oo_ratchet.goal"`, in `entry`; `openai` added to
`dependencies`; plus
this repository's own goal tables). The plugin directory is new and holds no
Python. Nothing else.

Executed check. The proposed module names were classified with `LayerConfig`
built from this repository's `pyproject.toml` layers table (the `LayerConfig`
class, `core/domain/layer_config.py`). All 24 `core/` modules in the table above
land in the ring named (9 domain, 8 application, 7 adapters, 0 mismatches).
`oo_ratchet.goal.cli` is `entry`, `oo_ratchet.goal.gateinput` is `adapters`, and
`oo_ratchet.goal` matches no ring (`None`). That is why one `entry` row,
`"oo_ratchet.goal"`, is added to the table, and why the prompt is a data file,
not a Python module. The same run showed the trap the naming avoids:
`oo_ratchet.core.domain.report` classifies as `adapters` and
`oo_ratchet.core.domain.apply` as `application`, because the outer-ring
patterns win. Unit 1b repeats the classification as a test.

Dependency direction. Domain imports only domain. Application imports domain
(and itself). Adapters import application and domain, and
`goal/gateinput.py` also imports the existing scanners, which are application
(`layers.scan`, `design.scan`) or domain (`suppression`, `oo`, `coupling`
scorers) or adapters (`coupling.gateinput`): all inward or sideways within the
adapters ring, which `DESIGN.md` 135-139 treats as allowed. Entry wires
everything. Network calls, subprocesses, `git`, and file reads and writes
appear only in `openaitext.py`, `openaidecisions.py`, `sourcefiles.py`, `scratchtree.py`,
`goalsettings.py` and `goalevents.py`, all
adapters, so the domain-purity edges stay at zero. `Proposals` reaches the
files only through `SourceFiles`, so the application ring does not touch the
file system.

OO targets. Data is frozen slotted dataclasses (no `__init__` to declare);
behaviour classes use `__new__` with private, class-level-annotated fields
(`Planner` implementations, `Proposals`, `OpenAiText`, `OpenAiDecisions`,
`GitScratchTree`, `GoalView`, the gauges). Every module starts with
`from __future__ import annotations`. Modules stay well under 400 code lines;
`goal/gateinput.py`, with three gauges, has 131. No
public attribute assignment: results are returned, not stored. `thick-entry`
(complexity at most 4): `GoalRun.run` routes among four actions, report,
summary, propose and guide (`--judge` is a modifier inside report and summary), and each does its work in a class built by the
wiring, so its complexity is 4. Unit 1b adds the new class names to the
`SINGLE_OWNER` style test's list.

Existing limits on the design. `GateOptions` grows to 30 fields. That is a
data record, so the OO metrics do not charge it, but `envied-data` could flag it
if several functions read many of its fields together. If it does, the fix is a
second options record for goal; the cost is one module.

## Build order

The rule from `CLAUDE.md`: the first commit is the smallest change a user would
notice, with its test, and independent units run in parallel worktrees. Every
unit has a time box (60 minutes for T3, 180 for T2) and its first commit within
30 minutes.

Unit 1, the first commit, is the one step everything else waits for. The
workflow allows a gating step at most an hour, so Unit 1 is cut to the smallest
slice a user would notice, and the rest of what was once in it runs in
parallel as Unit 1b. If Unit 1 has no commit at 30 minutes, the mission stops it
and respawns it narrower (for example, the `goal` gate and exit codes first,
the prompt-form text second).

| Unit | What the user sees | Test first (fails on `main`) |
|------|--------------------|------------------------------|
| 1 (60 minutes) | `oo-ratchet goal show src/oo_ratchet/` for the `layers` target prints the goal sentence and "Where you are" (how many gaps, or that the target is met) in prompt form and exits 0; on a fixture package with two forbidden imports it exits 0 in advise mode, 1 in enforce mode and 2 on an unknown key or an unexpected exception. | On `main`, `oo-ratchet goal show ...` prints `unknown gate 'goal'` and exits 2. The test runs the real entry point `oo_ratchet.__main__.main(["goal", "show", ...])` and a subprocess `uv run oo-ratchet goal show`, and compares the text with a golden file. |
| 1b (parallel, after Unit 1) | `--json`; this repository's `pyproject.toml` gains `[tool.oo-ratchet.goal.layers]`; the ring-classification test of the module names. Until Unit 5, the JSON omits `trade_cap`, `next` and `causes`. | The JSON golden file (without those three keys); the classification test fails on a module name no ring claims. |

Contents of Unit 1: `GoalSpec` (layers table only), `Gap`, `Distance`, the layers
gauge, `Gauge.measure`, a first `GoalView` (text), `goal/cli.py` with the
exception-to-exit-2 wrapper, the `GATES` and usage edits, the one
`pyproject.toml` row. The `design`, `oo`, `coupling` and `suppressions` keys
are rejected as "not yet supported" until their unit lands, so an adopter cannot
write a target the tool silently ignores.

Wave 0 starts now: Unit 1, and Unit 13, which needs nothing. Wave A starts when
Unit 1 has merged. The units below name what each depends on.

Wave A, after Unit 1, in parallel (each touches its own gauge and adds its check
to the validated keys):

- Unit 2: `design` and `design-advisory` gauges, `Rules.TIER0` move,
  gate-capable-only enforce rule, the layers/design overlap rule.
- Unit 3: `oo` and `coupling` gauges, with `GatePolicy.for_path` caps.
- Unit 4: `suppressions` gauge and the `allow` count.
- Unit 5: `Causes`, `Ranking`, `Remedies`, `Step`, `DefaultPlanner`, the fix
  list with `--next N`, `--cause` and `--all`, the ordered accept test
  `Distance.improves` and the `trade-cap` key. From this unit the JSON carries `trade_cap`, `next` and `causes`. Needs only `Gap`; it can use
  hand-built gaps.
- Unit 13 (ruling R18; wave 0, depends on nothing): advise mode for the four
  existing checks. A `mode` key in each gate's own table, defaulting to today's
  `enforce`, so no exit code moves. It does not depend on goal mode and runs
  from the start.

Wave B, parallel, after the Wave A units each one needs have merged:

- Unit 6 (depends on Unit 5): `improve.md`, `--guide`, `GitScratchTree` and `--summary --since SHA`
  (the session summary measured from git, ruling R16), the README and `docs/CONFIGURING.md` section.
- Unit 7 (depends on Units 5 and 6): the `oo-ratchet` Claude Code plugin with the `/oo-ratchet:improve`
  command and its `--rounds N` option. It follows the team's plugin and naming
  standards; the unit reads them first and records the plugin layout.
- Unit 8 (depends on Units 2, 3 and 4): this repository's full target, `make check-goal`, and a CI step in
  advise mode (the worked example the brief names, this repository reaching its own target; then switch the enforce
  targets on in a following change, as `docs/CONFIGURING.md` 475-485 does for
  the design gate).

Wave C, the optional advisor, parallel. No unit's tests touch the network in CI;
Unit 10's live integration test is opt-in:

- Unit 9 (depends on Unit 1; it takes the `Cause` and `Step` types from Unit 5, or
  hand-built ones): `TextModel`, `SourceFiles`, `ModelError`, `Prompt`, `ModelPlanner`, a
  fake `TextModel`. Nothing here depends on the model setting's final shape
  (ruling R15).
- Unit 10 (depends on Unit 1): `OpenAiText` (the Responses API, `store: false`, the `ModelProfile`
  table, `MODEL_TIERS` and `ModelChoice`) and the `openai` dependency, tested
  against a fake SDK client class. One opt-in live integration test confirmed
  the Responses API points on 2026-11-29 (Design 8, "Live test results") and
  settled the setting as `model` plus `effort` (ruling R15).
- Unit 11 (depends on Units 5 and 9): `Proposals` (the plan loop: prompt, call, strict parse, limits,
  print), tested with the fake model. It opens no scratch checkout.
- Unit 12 (depends on Units 5, 9, 10 and 11): wiring: the `llm` keys, `goal propose` (the noun-then-verb
  spelling of `--propose`) with `--dry-run-prompt`, the telemetry event and the privacy tests. It prints
  the plan as a numbered list (ruling R17). It adds the `effort` key, sent as `reasoning.effort`. A
  namespace selection makes module keys relative to each portion, so a dotted module cannot be
  mapped to a file under one root; `ScannedFiles` (an adapter around `SourceFiles`) finds each
  requested module among the scanned files by every dotted suffix of their paths, which keeps
  `ModelPlanner` at five parameters. The proposal event carries `outcome`, `provider`,
  `duration_ms` and `steps`; `prompt_bytes` is not recorded, because `Proposals` does not know the
  size of the prompt it did not build. The `ProposalSink` protocol is
  `proposed(outcome, steps, duration_ms)`.
- Unit 14 (depends on Units 6 and 10): the `Judge` port, `Question`, `Verdicts`, `OpenAiDecisions`, the
  `--judge` modifier, its telemetry event and privacy test, tested against a
  fake SDK client class. No questions and no first use are wired (ruling R19),
  so `--judge` exits 2 with "no judgment configured". It needs Unit 10, which
  adds the `openai` dependency its module-level import requires, and Unit 6,
  which delivers `goal summary`, the command `--judge` modifies; it is
  otherwise independent of Units 9, 11 and 12.
- Unit 16 (depends on Units 6 and 12): the first measurement. Run the same
  causes with a cheaper agent working alone, with the advisor's plans,
  and with the strong model working alone. Record, for each, cost,
  success rate and human interventions per session. Interventions are
  stop-and-ask events, rounds a person redirected, and manual edits before the
  final commit; all are countable from git history and `goal summary`. The
  measurement runs the advisor at the default `high` tier (ruling R15) and tests
  both hypotheses in Design 8: lower cost with a comparable
  success rate, and fewer interventions.

Wave D: Unit 15 (depends on Units 2, 3, 4 and 5), the goalpost guard (below).

Rollout: Unit 17 (depends on Unit 13 and on Jim saying "rollout"). It is the
command-map rename of the existing five commands and the docs that teach them
(README quick start, CHANGELOG, plugin text), coordinated with the five callers
(vox, quarry, lux, z-spec and punt-kit) in one change. It names those callers
and the version each pins, as `docs/WORKFLOW.md` requires for any change an
adopter sees. Nothing before it changes an existing command or exit code.

Goalpost guard (Unit 15). If `[tool.oo-ratchet.goal]` at the merge base loosened
(an `allow` rose, a target was removed, an enforce mode became advise, a design
target stopped counting a rule, the `trade-cap` rose), `goal` prints `WARNING: target changed since <sha>` and sets
`target_changed` in JSON. It never fails the run. It exists because an agent
that cannot reach the target could edit the target. It needs a base ref, so it
is optional and last.

## Test plan

Proof, per the repo rules, is a test that fails first and runs through the real
entry point. Names are indicative.

Golden outputs for ranking (`tests/goal/`):

- `test_ranking_golden`: hand-written `Gap` lists (a layer-edge cluster, IO
  edges, mixed tiers, advise and enforce targets, ties) to a golden JSON of
  ranked cause ids. Fails if the key order changes.
- `test_ranking_is_deterministic`: shuffle the input order 50 times; the output
  is byte-identical.
- `test_cause_ids_ignore_line_numbers`: change `line` and `detail` of gaps; ids
  are unchanged.
- `test_goal_on_eval_packages`: run `goal` on `evals/design/*/bad` and `good`
  with a table; golden text and JSON. The `good` variants are met, the `bad`
  ones are not, with the expected counts.

Config tests (`tests/goal/test_goal_spec.py`): one test per rule in Design 1,
each asserting the exact `GoalConfigError` text and exit 2 through the CLI:
unknown check table, unknown key, wrong type, negative `allow`, unknown rule, a
rule in two targets, a rule `layers` covers, `enforce` on `design-advisory`, no
target at all. A `goal`-level `mode = "enforce"` leaves `design-advisory` in
advise mode. A test that an adopter pyproject with a `goal` table leaves
`oo-ratchet oo check` output unchanged.

Distance and mode: `test_met_iff_every_allow_holds`;
`test_improves_accepts_a_trade_within_the_cap`;
`test_improves_rejects_a_trade_over_the_cap`;
`test_improves_rejects_a_higher_tier_that_rose`; `test_advise_never_fails`;
`test_enforce_fails_only_enforced_targets`; exit codes 0, 1 and 2 through `main`.

The model planner and the plan loop (`tests/goal/test_proposals.py`), a
scripted `TextModel`:

- a valid reply becomes a numbered plan and nothing is written to the work tree;
- a plan that names a path outside the repository is rejected (`rejected-path`);
- invalid JSON, a missing `steps` key, more than `max-steps` steps and an
  oversize reply are rejected (`rejected-reply`), retried only while `attempts`
  remain;
- a prompt over `max-prompt-bytes` exits 2 before any call;
- the work tree is byte-identical after every outcome and no scratch directory
  is created.

The OpenAI adapters (`tests/goal/test_openaitext.py` and
`tests/goal/test_openaidecisions.py`), against a fake SDK client class:

- every `OpenAiText` request carries `store: false`;
- `temperature` and `response_format` are sent only for a model whose profile
  lists them, and a model the profile does not know receives neither;
- a rate-limit error, a server error and a timeout become `ModelError`, with
  no response body in the message; a reply over the cap is refused;
- the base URL passed to the SDK comes only from `OO_RATCHET_LLM_BASE_URL`,
  even when `OPENAI_BASE_URL` is set;
- the domain and application rings import without the `openai` package
  present, which keeps the SDK import inside the adapters;
- `OpenAiDecisions` sends `predicate`, `choice` and `score` questions and maps
  the returned probabilities and confidence into `Verdicts`.

One opt-in live test, marked `integration` and skipped without
`OPENAI_API_KEY`, never runs in CI. It confirmed on 2026-11-29 that
`store: false` is accepted, which models reject `temperature` and
`response_format`, and that the tiers are models with effort as a separate
setting. Whether `client.decisions.create` answers as documented, and whether
the Decisions API retains requests, remain for Unit 14's live test.

Privacy and observability (`tests/goal/test_goal_privacy.py`):

- with `enabled = false`, and with `--propose` absent, a full `goal` run opens
  no socket (`socket.socket.connect` patched to fail the test);
- a unique sentinel string placed in a source file and in the fake key never
  appears in the diagnostic log file, the telemetry database, or any stderr
  line, on accept, reject and error paths (the existing log tests,
  `tests/test_log_redaction.py`, are the pattern);
- the emitted proposal event carries only the allowlisted attributes; an extra
  attribute is dropped by the schema, as TEL-3 requires;
- `--dry-run-prompt` prints the body and sends nothing;
- without `--judge`, and with `enabled = false` or the key variable unset, a
  full `goal show --cause` and `goal summary` run opens no socket, and a `--judge`
  run in those states exits 2 before any call;
- the emitted judgment event carries only the allowlisted attributes.

Exit codes of the other invocations (`tests/goal/test_goal_exit_codes.py`),
through `main`: `--cause` for a cleared id exits 0 and for an unknown id exits
2; `--summary --since` with a bad SHA exits 2; `--propose --dry-run-prompt`
with the key unset exits 2; a dirty work tree does not change `--propose`;
`--judge` without `--cause` or `--summary`
exits 2.

The repo's own gates: `make check` runs lint, type, test and the five gates on
the new modules. Unit 1b's test classifies the new module names against the
layers table (the executed check above, as a test). `tests/test_gate_boundaries.py`
gets the new class names.

## Failure modes

| Failure | What happens | Exit |
|---------|--------------|------|
| `pyproject.toml` unreadable or invalid TOML | `StateError`, one-line message | 2 |
| Unknown or wrongly typed goal key | `GoalConfigError` names the keys | 2 |
| No target table | message "no target declared" | 2 |
| `layers` target but no `[tool.oo-ratchet.layers]` table | same refusal as `LayerScan` (`LayerScan._config_of` in `layers/scan.py`) | 2 |
| A source file does not parse | lists the files; no partial distance | 2 |
| Source path is not a package directory | message | 2 |
| `--propose`, `enabled = false`, or key variable unset | refused before any network | 2 |
| `--propose` or `--propose --dry-run-prompt`, prompt over `max-prompt-bytes` | refused before any network, with the byte count and the limit | 2 |
| Model HTTP error, timeout, oversize or invalid reply | no plan, with a reason, logged at WARNING | 1 |
| Plan names an outside path, or holds too many steps | rejected, no plan printed | 1 |
| `goal summary` scratch checkout cannot be removed | logs WARNING and the path | 0 |
| `--propose --dry-run-prompt` with the key variable unset, `enabled = false` | refused before any network | 2 |
| `--cause ID` for a well-formed id with no gaps left | reported as cleared; if the module is not in the tree the message says so | 0 |
| `--cause ID` for an id that is malformed or names an undeclared check | message "unknown cause" | 2 |
| `--summary --since SHA` with a SHA that does not resolve or is not an ancestor of `HEAD` | message names the SHA | 2 |
| `--summary` cannot create its scratch checkout | message | 2 |
| `--judge` without `--cause` or `--summary` | usage error | 2 |
| `--judge` with no questions configured | message "no judgment configured"; nothing sent | 2 |
| `--judge` with the key variable unset or `enabled = false` | refused before any network | 2 |
| `--judge`, the Decisions API call fails or times out | message, logged at WARNING; no verdict printed | 2 |
| `--judge`, a probability near 0.5 | the verdict is marked "ask a person"; not an error | unchanged |
| Telemetry or log write fails | ignored; never changes the result (TEL-10) | unchanged |
| Unexpected exception in `goal` | logged at ERROR with traceback; one-line message (or the `{"error"}` object under `--json`) | 2 |

What fails closed: any condition that stops the tool knowing the answer exits
2, never 0 and never 1; any condition that stops it vouching for a plan
rejects the plan. A plan is printed only when the reply parsed, stayed within
`max-steps`, and named no outside path.

Residual failure modes the design does not close:

- A plan that passes the parser and is still wrong. The agent's change is
  checked by the repository's own checks and the accept test, and review stays
  the gate.
- A cause whose only fix makes a higher-priority count worse (a plateau). The
  tool reports; the agent asks.
- A trade within the cap still adds lower-level gaps. The cap bounds the
  damage per round; it does not bound it across many rounds.
- Grouping that is too coarse (one huge cause) or too fine (many tiny ones).
  The ids and the key are data; revisit with the worked example's results.

## Command glossary

This section lists every command oo-ratchet has today and every command this
design proposes, so the command map (ruling R12) is checked against the
whole set. The current commands were read from the tool's own help output at
version 0.7.0 plus the changes merged since. The tool is run as
`oo-ratchet <command> SRC [flags]`, where `SRC` is a package directory.
Running `oo-ratchet --help` prints the usage line only.

### Commands at version 0.7.0

This table is the flag-based command line this design started from; the
noun-verb map below replaced it (DES-008). Each command took one action flag (they exclude one another) and any number of
modifier flags. On `oo`, `coupling`, `suppressions` and `layers`, `--json` is an
action, and so is `--log` on `oo` and `coupling`: `GateSpec` rejects either
alongside `--check`. On `design`, `--json` is a modifier.

| Command | What it does | Action flags | Modifier flags |
|---------|--------------|--------------|----------------|
| `oo` | Scores each file on object-oriented design metrics. Must improve: no metric may get worse on a touched file, and at least one must improve. | `--check` `--update` `--reconcile` `--rebaseline` `--threshold` `--audit-completeness` `--relax FILE` `--rebaseline-files PATHS` `--log` `--json` | `--justify` `--reason` `--base-ref` `--require-base` `--tripwire` `--allow-no-improvement` `--allow-ci-write` `--source` `--namespace` |
| `coupling` | Scores how modules import each other and how cohesive classes are. Regression-only. | `--check` `--update` `--rebaseline` `--threshold` `--relax FILE` `--rebaseline-files PATHS` `--log` `--json` | `--justify` `--reason` `--base-ref` `--require-base` `--tripwire` `--allow-ci-write` `--source` `--namespace` |
| `suppressions` | Counts lint and type-ignore comments. The total may not rise. | `--check` `--update` `--rebaseline` `--threshold` `--relax FILE` `--json` | `--justify` `--reason` `--base-ref` `--require-base` `--tripwire` `--allow-ci-write` `--source` `--namespace` |
| `layers` | Checks that modules import only inward across the architecture's layers, against a baseline that can only shrink. | `--check` `--update` `--suggest` `--json` | `--base-ref` `--require-base` `--tripwire` `--allow-config-change` `--allow-ci-write` `--source` `--namespace` |
| `design` | Reports design smells. Advisory: findings never fail the run, except with `--enforce`. | none; reports by default | `--json` `--layers FILE` `--base-ref REF` (compares the merge base of REF and HEAD with the working tree; it replaces the former `--shadow-check REF`) `--enforce` (needs `--base-ref`) `--namespace` |

The `design` command's `--base-ref REF` scans the merge base of REF and HEAD,
not REF itself, so the baseline is the commit where the branch diverged. It
reports what the change adds and removes in design findings, and the OO metric
changes, as the former `--shadow-check REF` did (`ShadowReport`,
`design/shadow_report.py`; `fork_point` in `design/enforcement/output.py`). With
`--enforce`, only an added gate-capable finding exits 1. It replaces
`--shadow-check REF`; there is no alias (ruling R9).

Flags that appear in several commands mean the same thing in each:

- `--check`: compare the code with the baseline or the base commit, and exit 1
  if it got worse.
- `--update`: record the current scores as the baseline. It never records more
  than `--check` accepts against the same base; for suppressions that can be
  higher than a stale total in the baseline file.
- `--base-ref REF` and `--require-base`: compare against a git commit, and fail
  if it cannot be found. On `design`, `--base-ref` compares the merge base of REF
  and HEAD with the working tree.
- `--tripwire`: the mode for the run after a merge to the main branch.
- `--namespace NS`: scan several directories as one package.
- `--json`: print the result as one JSON value.

### Proposed commands

| Command | What it does | Flags |
|---------|--------------|-------|
| `goal` | Reports how far the code is from the declared target and prints the next fixes as a prompt. Exit 0, 1 or 2 (Design 4). | `--next N` (how many fixes to list) `--all` (list every cause) `--cause ID` (follow one cause) `--json` `--namespace NS` |
| `goal --summary` | Prints how the code moved across a session, measured from git at a starting commit and at each later commit. | `--since SHA` |
| `goal --guide` | Prints the slash command's prompt. | none |
| `goal --judge` | Optional. With `--cause` or `--summary`, sends a result to the Judge and prints each verdict as a probability. | needs `--cause ID` or `--summary` |
| `goal --propose` | Optional. Asks a model for a step-by-step plan for the first cause and prints it. It writes no files. | `--dry-run-prompt` (show what would be sent, send nothing) |
| `/oo-ratchet:improve` | A Claude Code slash command, shipped in the `oo-ratchet` plugin, that gives an agent the loop prompt. | `--rounds N` (cap on how many causes get worked) |

Settings and environment, not commands: the goal tables in `pyproject.toml`
(`mode`, `allow`, `trade-cap` (default 5); `rules` for `design` and
`design-advisory`; and the ten advisor keys `enabled`, `model`, `api-key-env`,
`timeout-seconds`, `max-prompt-bytes`, `max-reply-bytes`, `max-steps`,
`attempts` and `exclude`), the API key
variable (`OPENAI_API_KEY` by default), `OO_RATCHET_LLM_BASE_URL`, and
`OO_RATCHET_MODEL` for the advisor's default model.

### The command map: noun then verb

The team's command-line standard says commands are `<tool> <noun> <verb>`, that
each operation has one spelling and old spellings are not kept as aliases, and
that Jim approves a tool's command map before it changes. oo-ratchet today puts
the action in a flag. The approved map uses the standard's spelling for all six
commands, the five existing ones and `goal`, with no aliases and no exception.
The right-hand column is the command map, approved by Jim (ruling R12).

| Today or proposed | Noun-then-verb |
|-------------------|----------------|
| `oo-ratchet oo SRC --check` | `oo-ratchet oo check SRC` |
| `oo-ratchet oo SRC --update` | `oo-ratchet oo update SRC` |
| `oo-ratchet oo SRC --relax FILE --justify TEXT` | `oo-ratchet oo relax SRC --file FILE --justify TEXT` |
| `oo-ratchet coupling SRC --check` | `oo-ratchet coupling check SRC` |
| `oo-ratchet coupling SRC --update` | `oo-ratchet coupling update SRC` |
| `oo-ratchet suppressions SRC --check` | `oo-ratchet suppressions check SRC` |
| `oo-ratchet suppressions SRC --update` | `oo-ratchet suppressions update SRC` |
| `oo-ratchet layers SRC --check` | `oo-ratchet layers check SRC` |
| `oo-ratchet layers SRC --update` | `oo-ratchet layers update SRC` |
| `oo-ratchet layers SRC --suggest` | `oo-ratchet layers suggest SRC` |
| `oo-ratchet design SRC` | `oo-ratchet design list SRC` |
| `oo-ratchet design SRC --base-ref REF` | `oo-ratchet design diff SRC --base-ref REF`; with `--enforce`, `oo-ratchet design check SRC --base-ref REF` |
| `oo-ratchet goal SRC` | `oo-ratchet goal show SRC` |
| `oo-ratchet goal SRC --summary --since SHA` | `oo-ratchet goal summary SRC --since SHA` |
| `oo-ratchet goal --guide` | `oo-ratchet goal guide` |
| `oo-ratchet goal SRC --propose` | `oo-ratchet goal propose SRC` |

The other action flags in the 0.7.0 table became verbs too: `--reconcile` is
`reconcile`, `--audit-completeness` is `audit`, `--rebaseline` is `rebaseline`,
and `--rebaseline-files PATHS` is `rebaseline --file PATH` (repeatable).
`--log` is the `log` verb. A gate with no action flag reported its scores; that
is the `show` verb, and `--threshold` is `show --per-file`. `--json` is a global
flag, given before the noun or after the verb, not a verb. Flags that modify
an action keep their spelling. DES-008 records the full map. The five callers (vox,
quarry, lux, z-spec and punt-kit) update their Makefiles and CI in one
coordinated change, after Jim says "rollout" (ruling R10, Unit 17).

## Criteria map

| Requirement | Section |
|-------------|---------|
| Design to the product brief | all sections; the brief's five user outcomes map to Designs 1, 2, 4, 5, 6 and 8 |
| (1) Target and declaration in `[tool.oo-ratchet]`, unknown keys are errors | Design 1 |
| (2) Distance over existing gates and `(rule, module, symbol)` keys, tiers, advise/enforce | Designs 2 and 3 |
| (3) Command line, exit codes 0/1/2, text and `--json`, the improve command and session summary | Designs 4 and 5 |
| (4) Grouping into causes and deterministic ranking | Design 6 |
| (5) Planner Protocol in the application ring, model-free default, LLM adapter | Designs 7 and 8 |
| LLM adapter: OpenAI first, narrow ports, cryptd and langlearn study, DSPy confirmed or refuted, DSPy/SDK/HTTP tradeoffs, the Decisions API, verification loop, opt-in, logging and telemetry standards | Design 8 |
| Classical theory, adopted and rejected, mapped to classes | "Goal-driven agent theory" |
| Ring placement for every new module, passes the repo's own gates | "Ring placement and the repo's own gates" |
| Build order with a first step a user would notice and its test | "Build order" |
| Test plan: golden ranking, fake planner, verification loop | "Test plan" |
| Failure modes and what fails closed | "Failure modes" |
| Decisions with recommendation, evidence and cost to reverse | Rulings R21 to R30 |
| Every command, current and proposed, with its spelling under the command-line standard | "Command glossary" |
| Terms in plain words; which docs and code were read | "Terms in plain words"; "What this document covers and what was read" |
