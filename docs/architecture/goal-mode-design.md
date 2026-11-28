# Goal mode: technical design

Status: design for PL-1791, written for ratification by Jim before any code.
It implements the product brief (`docs/product-goal-mode.md` on branch
`goal-mode-design`, PR 77). It does not renegotiate the product. Every claim
about existing code cites a file and line on `main` at `aeffcbe`. Nothing here
is implemented; claims about behaviour of the new command are design intent
until the build steps' tests run.

## What this document covers and what was read

The document decides five things the brief left open: how a repository declares
its target, how distance is computed, how work is grouped and ranked, how the
command behaves, and how an optional LLM helper is called and checked. It ends
with a build order, a test plan, failure modes and the decisions Jim must make.

Read in full, in this worktree:

- `docs/product-goal-mode.md` (via `git show origin/goal-mode-design:...`),
  `CLAUDE.md`, `docs/WORKFLOW.md`, `docs/LAYERS.md`, `docs/DESIGN.md`,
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
  scorers, and the suppression scanner. I used their documented behaviour in
  `DESIGN.md` and their entry points. Where the design depends on a scorer
  detail, the build step that touches it re-reads it first.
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
- Goal-driven agent theory was consulted from general knowledge of the
  literature (goal-based agents, GPS and means-ends analysis, STRIPS, BDI,
  heuristic search), not from a file in the workspace. No page citations are
  given.

Two things were executed, not just read, and their output is quoted where
used: a search for DSPy across the Punt Labs tree (Decision 8) and a script
that classified the proposed module names with this repository's own
`LayerConfig` and `pyproject.toml` layers table (ring placement section).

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
| Planner | The part that turns a cause into a step: advice text, and optionally a proposed patch. |
| Patch | A set of whole-file replacements a model proposes for one cause. |
| Scratch tree | A throwaway checkout of `HEAD` where a proposed patch is tried. Nothing in it reaches the real work tree unless the user asks. |
| Ring | One of the four layers `entry`, `adapters`, `application`, `domain` (`docs/LAYERS.md`). |

## Goal-driven agent theory: what is adopted and rejected

| Theory | Adopted | Rejected | Where it lives |
|--------|---------|----------|----------------|
| Goal-based agent (an agent picks actions by whether they bring the world nearer a goal test) | The tool is the goal test and the measure of nearness. The coding agent is the actor. The tool never edits code on its own. | A utility-based agent that trades goals off with a weighted score: the repo's own shadow check rejects weighted sums (`DESIGN.md` 256-271). | `GoalSpec.met`, `Distance` |
| Means-ends analysis (GPS: find the difference between state and goal, pick the biggest, apply an operator that reduces it) | The ranking picks the difference that blocks the most important target first, then the one that removes the most gaps. Each remedy is an operator chosen by the kind of difference. | GPS's recursive sub-goals ("to apply this operator first achieve its precondition"). The coding agent handles preconditions; the tool re-measures after each step instead. | `Ranking`, `Remedies` |
| STRIPS operators (precondition, add list, delete list) | Each step states its delete list (the gap keys it must remove) and the add list it must keep empty (no new gaps). Verification checks that postcondition by measuring. | Searching over operator sequences. The effects of a code change cannot be written down in advance; they can only be measured. | `Step.clears`, `Proposals` verification |
| BDI (beliefs, desires, intentions; keep an intention until done or failed) | Beliefs are the latest measurement, rebuilt on every call and never cached. Desires are the declared targets. The intention is the chosen cause, kept by its stable id until it is cleared or has failed three attempts. | A stored intention, deliberation cycles and multi-agent commitment. The tool stays stateless so an adopter changes no state file. The agent holds the id. | `Snapshot`, `--cause ID` |
| Heuristic search (greedy best-first, hill climbing, A*) | Greedy best-first on a fixed priority key, and hill climbing with a strict accept test: a move is kept only if no check's count rose and the targeted check's count fell. | A*, because no admissible cost model exists for "effort to refactor". Backtracking beyond discarding a rejected patch. | `Ranking`, `Distance.dominates` |

The known weakness of hill climbing applies. A cause whose only fix raises
another check's count (a trade) is a plateau. The design does not hide it: the
pursue guide tells the agent to stop and ask Jim at that point, which is the
"real design fork" the brief names.

## Decision 1: the target and how a repository declares it

Decision. A repository declares its target in `pyproject.toml`, in one table
per check under `[tool.oo-ratchet.goal]`. The presence of a check's table is
the declaration that the check is part of the target. Example (this
repository's intended target):

```toml
[tool.oo-ratchet.goal]
mode = "advise"                 # default mode for every target below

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

[tool.oo-ratchet.goal.llm]      # optional; Decision 8
enabled = false
```

Keys, all validated, none guessed:

| Table | Key | Type | Default | Meaning |
|-------|-----|------|---------|---------|
| `goal` | `mode` | `"advise"` or `"enforce"` | `"advise"` | Mode of every target that sets none. |
| each check | `mode` | same | the `goal` mode | Mode of this target. |
| each check | `allow` | integer, 0 or more | 0 | Gaps the target tolerates. Met when the count is at most `allow`. |
| `design` | `rules` | list of rule names | the gate-capable rules not counted by `layers` | Which design rules count. |
| `design-advisory` | `rules` | list of rule names | every non-gate-capable rule | Which advisory rules count. |
| `goal.llm` | see Decision 8 | | | |

Validation. A `GoalSpec.from_table` classmethod, in the same style as
`CouplingConfig.from_table` (`coupling/config.py` lines 62-76), raises
`GoalConfigError` for: an unknown check table, an unknown key (the message
names the keys, as `unknown [tool.oo-ratchet.coupling] keys: [...]` does), a
wrong type, a negative `allow`, an unknown rule name, a rule listed in two
targets, a rule that `layers` already counts (see Decision 2), `mode =
"enforce"` on a target holding any advisory rule (Decision 3), and no check
table at all. `goal` exits 2 on any of them (Decision 4).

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

## Decision 2: the distance function

Decision. Distance is an absolute count of gaps over the working tree, per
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
| `layers` | `LayerScan.violations`, `.io_edges`, `.unassigned`, unresolvable imports (`layers/scan.py` 104-131) | one violating import edge, one domain IO edge, one module no layer claims | `layer-edge` or `io-edge` or `unassigned-module` / source module / target module (empty for unassigned) | 0 |
| `design` | `DesignScanner(...).result.findings` (`design/scan.py`), modules keyed with `DesignScanner.module_key` as the shadow check does | one finding of a counted rule | the finding's rule / module / symbol | 0 for `size-cap`, `layer-import`, `domain-io`; else 1 |
| `design-advisory` | same scan | same | same | 0 or 1 by the same set |
| `oo` | scores vs `GatePolicy(OO_METRICS.items)` (`oo/thresholds.py`), `Metric.meets` | one (file, metric) pair missing its absolute target | metric name / repo-relative path / "" | 2 |
| `coupling` | `GateInput.measurement` and `.policy` (`coupling/gateinput.py` 30-57), per-path caps applied by `GatePolicy.for_path` | one (file, metric) pair missing its target | metric / path / "" | 2 |
| `suppressions` | the `Tally` (`core/domain/tallies.py`) | one suppression comment, repeated per count | category / path / "" | 2 |

Rules:

1. Distance holds one count per target, plus totals per tier. `met` for a
   target means count at most `allow`; overall `met` means every target is met.
   The excess shown to the user is `count - allow`.
2. Each real problem is counted once. `layers` already reports every forbidden
   import edge, every domain IO edge (the purity edges) and every unassigned
   module at 100% precision. When a `layers` target is declared, the design
   rules `layer-import`, `domain-io` and `unlayered-module` are excluded from
   `design` and `design-advisory`, and listing one in `rules` is a config
   error. Without a `layers` target the design rules count as written. This
   avoids double counting a single import as an edge and as a design finding
   (the two count differently: `LAYERS.md` line 72 and `docs/clean-architecture-plan.md`
   lines 499-505).
3. Baselines are ignored. A violation held in `.oo-layers-baseline.json` is
   still a gap. The baseline is the guard (the ratchet), the target is the
   destination; this repository's layers baseline is empty, so the difference
   shows only in adopters. Decision 4 in the list for Jim asks whether to keep
   this.
4. A file the scanners cannot parse is not a gap. `goal` exits 2 and lists the
   files, as `design` does ("rather than presenting an incomplete scan as an
   improvement", `DESIGN.md` 275-277).
5. Comparing two distances for "did it fall" uses dominance, not a sum and not
   a lexicographic order: `after.dominates(before)` is true when no target's
   count is higher and at least one is lower. A lexicographic test would
   accept "Tier 0 down by one, Tier 1 up by fifty".

Rejected alternatives.

- A weighted scalar score. The weights are arbitrary, an agent can game them,
  and the repo's own design check refuses weighted sums (`DESIGN.md` 266-267).
- A percentage or health score. It hides zero, and it is not tied to work:
  adding code changes the denominator.
- Distance as change from the baseline or the merge base. That is what the
  ratchets and `--shadow-check` already report. A goal is absolute.
- Counting magnitude (how far over a limit a metric is). It is used only to
  break ties in ranking (Decision 6), never in distance, so distance is zero
  exactly when the target is met.
- One shared gap list for the design check's keys and layers edges merged by
  matching names. A design `layer-import` key names an imported symbol and a
  layers edge names a module pair; the two do not map one to one (`DESIGN.md`
  284-289 says the same of the shadow check).

Tier ownership. The Tier 0 set lives today in `KeyChanges.TIER0`
(`design/shadow_keys.py` line 24). New core modules may not import `design`
(`tests/test_gate_boundaries.py` 65-76), so build step 2 moves the set to
`Rules.TIER0` beside `Rules.GATE_CAPABLE` (`core/domain/findings.py` line 70)
and makes `KeyChanges` read it. One source of truth.

## Decision 3: advise and enforce

Decision. One `Mode` value (`ADVISE`, `ENFORCE`) is defined once, in the domain
ring, and every goal target carries one. Resolution: the target's `mode`, else
the `goal` table's `mode`, else `advise`.

Behaviour:

- Advise: the report states the distance and the next step. The exit code is 0
  whether or not the target is met.
- Enforce: the exit code is 1 when the target is not met.
- Overall: exit 1 when any enforce-mode target is not met, else 0.
- JSON always carries `met` (every target, advise included) and, per target,
  `mode` and `met`. An agent decides "am I done" from `met`, never from the
  exit code, so advise-mode targets still define done for it.

Gate-capable rules. Only rules measured right at least 90% of the time may be
enforced (`DESIGN.md` 290-310; `Rules.GATE_CAPABLE`, `findings.py` 70-80): that
is the line the existing `--enforce` already draws (`enforcement/output.py` 43-51).
`design` holds exactly those, so it may be enforced. `design-advisory` holds the
rest and a config of `mode = "enforce"` on it is an error: the tool refuses to
fail a build on a rule that is wrong more than a third of the time. `layers`,
`oo`, `coupling` and `suppressions` are existing hard gates and may be enforced.

Answer to the open product question. Enforce is per target, as above. A
repository can enforce `layers` while advising on everything else.

What this does not do. The four existing gates (`oo`, `coupling`,
`suppressions`, `layers`) still enforce only; `design` advises unless
`--shadow-check --enforce`. The brief's rule, "every check can advise or
enforce", is met inside goal mode here. Giving the existing commands their own
`mode` key is a separate change because it alters the exit behaviour adopters'
CI relies on; Decision 14 in the list asks Jim.

Rejected alternatives.

- One mode for the whole goal. It cannot express Jim's own example (enforce
  "no layer violations", advise on the rest).
- A mode per rule. The config grows by 17 keys and the mode would not follow a
  natural boundary; precision does, and the `design` / `design-advisory` split
  already follows it.
- Exit 1 whenever the goal is unmet, whatever the mode. It breaks the rule that
  advise never fails.
- A `--enforce` run flag on `goal`. The config already says it, and a flag
  invites a command line that disagrees with the reviewed file. It can be added
  later at the cost of one flag.

## Decision 4: command line and exit codes

Decision. A sixth gate name, `goal`, in the `GATES` dictionary
(`gates.py` 13-19) and in `Dispatcher.USAGE` (`__main__.py` 24-27). That gives
it the existing diagnostic log and the `oo-ratchet.cli.goal` usage event for
free, because `Usage` declares one event per `GATES` key (`usage.py` 73-83).
The command is built on the shared `GateSpec` and `GateCommand`
(`gate_options.py` 88, 192), as the other gates are.

```text
oo-ratchet goal [SRC ...] [--namespace NS]            # report: distance and next step
    [--json]                                          # one JSON value on stdout
    [--all]                                           # list every cause, not the top 5
    [--cause ID]                                      # status and advice for one cause
    [--propose [--apply] [--dry-run-prompt]]          # Decision 8
    [--guide]                                         # print the pursue instructions
```

`--propose` and `--guide` are actions (mutually exclusive); the rest are
modifiers. `--apply` and `--dry-run-prompt` need `--propose`; the existing
`Needs` rule type states that (`gate_options.py` 71-86). Six new fields join
`GateOptions` (`propose`, `guide`, `apply`, `dry_run_prompt`, `all`, `cause`),
taking it from 21 to 27 fields. That growth is the price of the repo's
"one option set" decision (`docs/clean-architecture-plan.md` 412-418).

Exit codes, for the report:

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
with `FAIL:` for a bad config (`docs/CONFIGURING.md` 118-122). An unexpected
exception still ends in a traceback and Python's exit 1, as for every gate
today (`__main__.py` 57-65); `--json` consumers treat missing JSON as an error.

For `--propose`: 0 means a verified patch was produced, 1 means no patch
passed verification, 2 means the request was invalid (dirty tree, key variable
unset, LLM not enabled, unknown provider, verification commands fail on the
unpatched tree).

Text output (the golden form; `next` is always shown, listed causes are the
top 5 unless `--all`):

```text
goal: NOT MET (distance 9; tier 0: 3, tier 1: 4, tier 2: 2)
  layers            enforce   allow 0   count 3   excess 3   NOT MET
  design            enforce   allow 0   count 2   excess 2   NOT MET
  design-advisory   advise    allow 0   count 2   excess 2   NOT MET
  oo                enforce   allow 0   count 2   excess 2   NOT MET
  coupling          enforce   allow 0   count 0   excess 0   met
  suppressions      enforce   allow 19  count 19  excess 0   met
next: layers:edge:oo_ratchet.source_set  (tier 0, clears 3, touches 3 modules)
  why: 3 domain modules import oo_ratchet.source_set, an adapters module
  advice: move what they use behind a Protocol in the application ring and
          implement it in an adapter; see docs/LAYERS.md
other causes: 4 (--all lists them)
```

JSON output (one object, keys sorted, byte-identical across runs on the same
tree):

```json
{
  "version": 1,
  "met": false,
  "distance": {"total": 9, "tiers": {"0": 3, "1": 4, "2": 2}},
  "targets": [
    {"check": "layers", "mode": "enforce", "allow": 0, "count": 3,
     "excess": 3, "met": false}
  ],
  "next": {"id": "layers:edge:oo_ratchet.source_set", "check": "layers",
           "tier": 0, "clears": 3, "modules": 3, "why": "...", "advice": "..."},
  "causes": [{"id": "...", "gaps": [{"rule": "layer-edge", "module": "...",
              "symbol": "..."}]}]
}
```

A failure under `--json` is one object `{"error": "<message>"}` on stdout with
exit 2, as `cli.md` CLI-11 requires (lines 140-157); diagnostics go to the log
and stderr only.

Rejected alternatives.

- `oo-ratchet goal status` and `oo-ratchet goal pursue` (noun, verb). The
  standard prefers noun-verb (CLI-2), but every existing command here is
  `oo-ratchet <gate>`, and a pursue verb would be a command that edits code.
  The standard also requires Jim to approve the command map (CLI-4); this is
  Decision 6 in the list.
- Exit 1 for crash and unmet alike. See above.
- Printing the whole cause list by default. With hundreds of gaps this is the
  noise the brief wants to remove ("an agent does not have to choose among
  hundreds of findings").

## Decision 5: the pursue command

Decision. `/pursue` is a Claude Code slash command whose instructions live in
the tool, not in the adopter's repository. The package ships the instructions
as a data file, `src/oo_ratchet/goal/pursue.md`, and `oo-ratchet goal --guide`
prints it. This repository's `.claude/commands/pursue.md` is a stub of three
lines: run `oo-ratchet goal --guide` and follow it. The instructions therefore
change with the installed version and cannot drift from the command's flags.

The instructions the guide holds, in order:

1. Run `oo-ratchet goal <src> --json`. If `met` is true, stop and say so.
2. Take `next`. Remember its `id`: that is the intention. Keep working on it
   until `oo-ratchet goal --cause <id> --json` reports `cleared` (the cause no
   longer exists) or three attempts have failed.
3. Make the change the advice describes. If the repository enabled the LLM
   helper, `--propose` may supply a verified patch; review it, then `--apply`.
4. Run the repository's own checks. Run `goal` again. Keep the change only if no
   target's count rose. Otherwise revert it.
5. Commit one cause per commit. Repeat from 1.
6. Stop and ask a person only at a real design fork: the cause failed three
   attempts, the only fix raises another check's count (a trade), or the
   target itself looks wrong. Never edit `[tool.oo-ratchet.goal]`, a baseline
   or an audit file to reach the target.

Rejected alternatives.

- A plugin or a skill package. This repository ships a PyPI command line, not a
  plugin; a plugin needs its own distribution and version.
- An MCP tool. Projection rules (`cli.md` CLI-9) are about product
  capabilities; "pursue" is an instruction to an agent, not a capability.
- Writing the instructions into each adopter's `CLAUDE.md`. The standard
  forbids a tool managing text inside `CLAUDE.md` (`tool-enable-disable.md`
  2.1). A future `enable` verb could deposit the stub; that is out of scope
  here.

## Decision 6: causes and the next-step ranking

Decision. Gaps are grouped into causes by fixed rules and ranked by a fixed key.
No model takes part, so the output is deterministic and testable. Identity is
derived from gap keys, never from line numbers, so an id survives edits that do
not change the cause.

| Gaps | Grouped by | Cause id |
|------|-----------|----------|
| `layer-edge` | imported (target) module and the ring pair | `layers:edge:<target module>` |
| `io-edge` | importing module | `layers:io:<module>` |
| `unassigned-module`, unresolvable imports | the module's parent package | `layers:unassigned:<package>` |
| design rule gaps | rule and module | `design:<rule>:<module>` |
| `data-clump` | the shared name set in `detail` | `design:data-clump:<first 8 hex of sha256(detail)>` |
| `oo` and `coupling` metrics | file | `oo:<path>`, `coupling:<path>` |
| `suppressions` | file | `suppressions:<path>` |

Ranking key, ascending, all parts total so equal keys cannot occur:

1. mode: causes of enforce-mode targets before advise-mode ones (what blocks a
   build comes first);
2. tier of the cause's worst gap, lowest first (Tier 0 before 1 before 2, the
   order of the shadow verdict, `DESIGN.md` 256-264);
3. gaps cleared, most first (greedy yield);
4. distinct modules touched, fewest first (cheapest first);
5. the id string.

Why: this is means-ends analysis. The difference that blocks the most
important target comes first, then the largest difference, then the cheapest
remedy. Only the first two parts encode policy; parts 3 to 5 make the order
total.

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

## Decision 7: the planner Protocol

Decision. The planner is a `Protocol` in the application ring. It turns the
cause the ranking chose into a step. A model-free default and a model-backed
implementation both satisfy it:

```python
class Planner(Protocol):
    def plan(self, cause: Cause, snapshot: Snapshot) -> Step: ...

@dataclass(frozen=True, slots=True)
class Step:
    cause: Cause
    advice: str                  # from Remedies; always present
    patch: Patch | None          # None from the default planner
    clears: tuple[GapKey, ...]   # the delete list: gaps the step must remove
```

- `DefaultPlanner` (application ring): returns the step with `Remedies` advice
  and no patch. This is what runs with no configuration.
- `ModelPlanner` (application ring): holds a `ChatModel` port, builds the prompt
  from the cause and the cause's files, calls the model, parses the reply into a
  `Patch`. It contains no network code, so a fake `ChatModel` tests it.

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

class ChatModel(Protocol):
    def complete(self, request: ChatRequest) -> ChatReply: ...

class Scratch(Protocol):
    def write(self, files: Mapping[str, str]) -> None: ...
    def diff(self) -> str: ...
    def run(self, argv: Sequence[str], timeout: float) -> CommandResult: ...
    @property
    def root(self) -> Path: ...

class ScratchTree(Protocol):
    def open(self) -> ContextManager[Scratch]: ...      # detached checkout of HEAD

class EventSink(Protocol):
    def proposal(self, outcome: str, duration_ms: float, prompt_bytes: int, files: int) -> None: ...
```

Rejected alternatives.

- A planner that also ranks. It would let a model choose what the goal is.
- Putting `ModelPlanner` in the adapters ring. It does no input or output once
  `ChatModel` is a port, and the prompt and reply parsing are logic worth unit
  tests in the same place as the other application code.
- One `Planner` per check. The causes differ by check but the planner's job is
  the same; the difference is data in `Remedies` and in the prompt.

## Decision 8: the LLM adapter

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
  lazily inside the adapter.
- `cryptd/internal/inference/client.go` is an OpenAI-compatible chat client
  in Go, 188 lines. Shape worth keeping: a `Message` of role and content
  (lines 22-32), `Options` of temperature and max tokens (35-41), a base URL,
  model and API key sent as a bearer header (43-49, 143), a default 10 s
  timeout (83), a 1 MiB response cap (152-159), an error that carries the
  status and the first 200 characters of the body (109-119, 162), and "callers
  own JSON parsing" (the client returns the reply text, line 121). Not worth keeping: the
  key lives in the client struct as a plain field, and it has no retry or
  logging, which Python code here must add under the logging standard.

### Decision: plain HTTP, behind a provider-neutral Protocol

Decision. `ChatModel` is the provider-neutral Protocol. The first
implementation, `OpenAiChat`, speaks OpenAI's chat completions endpoint
(`POST {base}/v1/chat/completions`) with the standard library's
`http.client.HTTPSConnection`. A small registry maps a provider name to a
factory, as in `langlearn-imagegen`; only `"openai"` exists. An unknown name is
a config error (exit 2).

| Option | Dependency weight | Determinism | Testability | Offline | Verdict |
|--------|-------------------|-------------|-------------|---------|---------|
| Plain HTTP (`http.client`) | none; the project has one dependency, `punt-observe` (`pyproject.toml` line 9) | full control of request and retry; model output still varies, so temperature 0 and a recorded `seed` | a local loopback test server stands in for the API | no network unless `--propose` | chosen |
| OpenAI SDK | adds `openai` and its tree (httpx, pydantic, anyio and more) to every adopter's dev environment, where version clashes are likely | SDK retries are hidden behaviour | fake the client class | same | rejected for now; fits as an optional extra later, with the lazy import `langlearn-imagegen` uses |
| DSPy | a large tree (an LLM routing layer and more), for prompt compilation and optimisation | optimisation is nondeterministic by design | hard | needs an LM at import of programs | rejected: not used anywhere in the workspace, and this task needs one fixed prompt and a strict parser, not prompt search |

`http.client` also avoids ruff's `S310` (URL-open scheme audit), which `urllib`
would raise; this repo counts every suppression and refuses a net increase
(`CLAUDE.md`, "check-suppressions"), so the choice keeps the count unchanged.
That is a prediction from the rule's description, to be confirmed by `make lint`
in the build step.

Cost to reverse: one module. Everything above `ChatModel` is unchanged if the
adapter later wraps the SDK.

Endpoint choice. Chat completions, not OpenAI's newer Responses API: it is the
lingua franca of OpenAI-compatible servers (`cryptd` targets llama.cpp and
ollama with the same call), so a second provider that speaks it needs a base URL
and no new adapter. This is a high-confidence recommendation, not a verified
claim about every server.

### What the model is asked to do

The model gets one cause, not the goal. The prompt holds: the cause's gaps
(rule, module, symbol), the `Remedies` advice, the text of the files named by
those gaps (capped, with `exclude` globs applied), the ring table, and an
instruction to reply with one JSON object `{"files": {"<path>": "<new full
content>"}, "summary": "<one sentence>"}` and nothing else. The request sets
`temperature` 0 and `response_format` `json_object`. Whole-file replacement,
not a unified diff: models place diff hunks badly, and the tool can compute the
diff itself from the old and new text.

Limits (all in `[tool.oo-ratchet.goal.llm]`, all with defaults):

| Key | Default | Meaning |
|-----|---------|---------|
| `enabled` | `false` | master switch; off means no call can happen |
| `provider` | `"openai"` | registry key |
| `model` | required when enabled | no default, because a shipped default goes stale |
| `api-key-env` | `"OPENAI_API_KEY"` | the name of the environment variable holding the key; the key itself is never in a file |
| `timeout-seconds` | 60 | per request |
| `max-prompt-bytes` | 60000 | refuse to send more |
| `max-reply-bytes` | 1048576 | response cap, as `cryptd` |
| `max-files` | 8 | files a patch may write |
| `attempts` | 2 | calls for one cause, retrying only an unparseable reply |
| `exclude` | `["**/.env*", "**/*.pem", "**/*.key", "**/*secret*"]` | files never sent |
| `protected` | pyproject.toml, `.oo-*`, `.suppression-*`, `Makefile`, `.github/**` | files a patch may never write |
| `verify` | `[]` | repository checks as argv lists, for example `[["make", "check"]]` |

The base URL is not a repository setting. It is read from the environment
variable `OO_RATCHET_LLM_BASE_URL`, default `https://api.openai.com`. A setting
in a repository file could be changed by a pull request to send the API key and
the source to another host; an environment variable is the user's own.

### Opt-in, egress and the three consents

No source leaves the machine unless all three hold:

1. `[tool.oo-ratchet.goal.llm] enabled = true` in the repository;
2. the user (or the agent) passes `--propose` on that run;
3. the key variable named by `api-key-env` is set in the environment.

`oo-ratchet goal --propose --dry-run-prompt` prints the exact request body and
its byte count and sends nothing, so the user sees what would leave. A plain
`goal` run never opens a socket.

### The verification loop (fails closed)

`Proposals.run(cause)` in the application ring:

1. Refuse (exit 2) if the work tree is dirty. The patch is built on `HEAD`, so
   verification is exact and `--apply` is a clean fast path.
2. Open a `ScratchTree`: a detached `git worktree` of `HEAD` in a private
   temporary directory, removed afterwards (the shadow check already does this
   for its base scan, `DESIGN.md` 237-239).
3. Measure the baseline distance in the scratch tree with `GaugeSet.at(root)`.
   Run every `verify` command there. If any fails on the unpatched tree, refuse
   (exit 2): a failure afterwards could not be attributed.
4. Call the planner. Reject at once, without writing, a patch that names a
   path outside the repository, a protected path, more than `max-files` files,
   a non-UTF-8 reply, or a deletion of a test file.
5. Write the files into the scratch tree. Measure again.
6. Accept only if all hold: the cause's own gaps are gone from the cause's check;
   `after.dominates(before)` (no target's count rose); no per-file OO or coupling
   metric of a touched file got worse (the shadow comparison,
   `design/comparison.py` 12-47, over the scratch tree and `HEAD`); and every
   `verify` command exits 0.
7. On accept, print the diff the tool computed. With `--apply`, write the files
   to the real work tree after re-checking that `HEAD` and a clean tree are
   unchanged. The tool never commits.
8. On reject, record the reason, try again only if the failure was an
   unparseable reply and `attempts` remain, and exit 1.

Every unexpected condition (HTTP error, timeout, oversize reply, invalid JSON,
a scratch-tree failure, a timed-out command) is a rejection with a named reason,
never an accepted patch.

### Logging and telemetry

Logging follows `logging.md` and `python-logging.md`. The module logger is
`logging.getLogger(__name__)` (PY-LOG-2); the diagnostic file and redaction are
the existing `DiagnosticLog` and `punt-observe`.

| Standard | What the adapter does |
|----------|-----------------------|
| LOG-2: never log prompts, source, keys | Logs counts and sizes only: provider, model name, prompt bytes, files named, reply bytes, status code. The prompt, the file text and the reply text are never passed to a logger. |
| LOG-3, LOG-13: decisions and boundary crosses, symmetric outcomes | One INFO line per call at the boundary ("Asked openai for a patch for 1 cause: 4 files, 18432 bytes") and one for the result ("Proposal accepted" or "Proposal rejected: distance-rose"). |
| LOG-14: escape untrusted values | Provider error text is logged with `%r` after taking only the status and the `error.type` token; the body is never logged. An OpenAI 401 body can echo a partial key, so the body is not trusted. |
| LOG-15: security events at WARNING | A refused protected path, a key variable that is unset, and a patch that names a path outside the repository log at WARNING with the reason kind only. |
| LOG-6: final-record redaction | Provided by `punt-observe`; it masks bare credentials. The adapter also never gives it one: the key is read when the request is sent and held in a private field whose `repr` is masked. |

Telemetry follows `telemetry.md` through `punt_observe.telemetry` only (TEL-2).
The `goal` command's usage event (`oo-ratchet.cli.goal`, schema 1: `outcome`
and `duration_ms`) comes for free from `GATES`. The helper adds one event,
`oo-ratchet.goal.proposal` schema 1, an allowlist of typed attributes (TEL-3):
`outcome` as a closed enum (`accepted`, `rejected-distance`, `rejected-metrics`,
`rejected-checks`, `rejected-protected`, `rejected-reply`, `model-error`),
`provider` as a closed enum (`openai`), `duration_ms`, `prompt_bytes`
(a size), `files` (a count). No path, no prompt, no model name (free text,
TEL-4). `usage.py` takes the extra schema through its constructor; the entry
passes an `EventSink` implemented in the adapters ring to `Proposals`.
Telemetry failure never changes the result (TEL-10); off switches are the
existing ones (TEL-9).

### Residual risks of the helper

- A model-written patch can contain bad code that still passes the checks. The
  design narrows this (protected paths, no test-file deletion, the repository's
  own `verify` commands, no commit by the tool) but does not remove it. The
  existing review process (agent review plus Devin, `docs/WORKFLOW.md`) stays
  the gate. State this in the guide.
- Source files can contain a secret in ordinary code; `exclude` globs match by
  name only. `--dry-run-prompt` is the user's check.
- Source comments can try to steer the model. The model's reply is data (a map
  of files), it cannot run anything, and the deterministic tests decide.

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
| `core/domain/distance.py` | domain | `Distance`, `dominates`, `met`, tier totals |
| `core/domain/causes.py` | domain | `Cause`, `Causes.group` (the grouping table) |
| `core/domain/ranking.py` | domain | `Ranking`, the ranking key |
| `core/domain/remedies.py` | domain | `Remedies`, the rule to advice table |
| `core/domain/patches.py` | domain | `Patch`, `PatchLimits`, `PatchRefusal` (path and size rules) |
| `core/domain/chat.py` | domain | `ChatMessage`, `ChatRequest`, `ChatReply`, `ChatError` |
| `core/application/goalports.py` | application | the Protocols in Decision 7 |
| `core/application/goalcheck.py` | application | `GoalCheck`: gauges to `Snapshot`; `--cause` status |
| `core/application/goalplanner.py` | application | `Planner`, `Step`, `DefaultPlanner` |
| `core/application/prompts.py` | application | `Prompt`: builds a `ChatRequest` and its byte count |
| `core/application/modelplanner.py` | application | `ModelPlanner` over `ChatModel` |
| `core/application/proposals.py` | application | `Proposals`: the verification loop |
| `core/adapters/goalsettings.py` | adapters | reads `[tool.oo-ratchet.goal]` through `PyprojectConfig` into `GoalSpec` |
| `core/adapters/goalview.py` | adapters | `GoalView`: text and JSON rendering |
| `core/adapters/openaichat.py` | adapters | `OpenAiChat`, the provider registry |
| `core/adapters/scratchtree.py` | adapters | `GitScratchTree`, command runner with timeout and process-group kill |
| `core/adapters/goalevents.py` | adapters | `EventSink` over `punt_observe.telemetry` |
| `goal/__init__.py` | entry | empty package marker |
| `goal/cli.py` | entry | `SPEC`, `GoalRun`, `main` (matches `oo_ratchet.*.cli`) |
| `goal/gateinput.py` | adapters | the four gauge classes over the existing scanners (matches `oo_ratchet.*.gateinput`) |
| `goal/pursue.md` | data | the guide text |

Why the gauges are in `goal/`, not `core/`: they call `design.scan`,
`layers.scan` and the gate inputs, and `core` may not import `design`
(`tests/test_gate_boundaries.py` 65-76). Each gate's `gateinput.py` already
plays this role for its gate (`coupling/gateinput.py`); `goal/gateinput.py`
follows that pattern.

Edits to existing modules: `gates.py` (one entry), `__main__.py` (usage text),
`gate_options.py` (six fields and the goal `GateSpec`), `usage.py` (accept extra
schemas), `core/domain/findings.py` and `design/shadow_keys.py` (move `TIER0`),
`pyproject.toml` (one row, `"oo_ratchet.goal"`, in `entry`, plus this
repository's own goal tables). Nothing else.

Executed check. I classified the proposed module names with `LayerConfig` built
from this repository's `pyproject.toml` layers table (the `LayerConfig` class,
`core/domain/layer_config.py`). Result, for the final names in the table
above: all 19 `core/` modules landed in the ring named (8 domain, 6
application, 5 adapters, 0 mismatches), `oo_ratchet.goal.cli` is `entry`,
`oo_ratchet.goal.gateinput` is `adapters`, and `oo_ratchet.goal` and
`oo_ratchet.goal.guide` match no ring (`None`). That is why one `entry` row,
`"oo_ratchet.goal"`, is added to the table, and why the guide is a data file,
not a Python module. The same run showed the trap the naming avoids:
`oo_ratchet.core.domain.report` classifies as `adapters` and
`oo_ratchet.core.domain.apply` as `application`, because the outer-ring
patterns win. Build step 1 repeats the classification as a test.

Dependency direction. Domain imports only domain. Application imports domain
(and itself). Adapters import application and domain, and
`goal/gateinput.py` also imports the existing scanners, which are application
(`layers.scan`, `design.scan`) or domain (`suppression`, `oo`, `coupling`
scorers) or adapters (`coupling.gateinput`): all inward or sideways within the
adapters ring, which `DESIGN.md` 135-139 treats as allowed. Entry wires
everything. HTTP, subprocess, `git` and file writes appear only in
`openaichat.py`, `scratchtree.py`, `goalsettings.py` and `goalevents.py`,
all adapters, so the domain-purity edges stay at zero.

OO targets. Data is frozen slotted dataclasses (no `__init__` to declare);
behaviour classes use `__new__` with private, class-level-annotated fields
(`Planner` implementations, `Proposals`, `GoalCheck`, `OpenAiChat`,
`GitScratchTree`, `GoalView`, the gauges). Every module starts with
`from __future__ import annotations`. Modules stay well under 400 code lines;
the largest, `goal/gateinput.py` with four gauges, is estimated at 250. No
public attribute assignment: results are returned, not stored. `thick-entry`
(complexity at most 4): `GoalRun.run` routes among three actions, report,
propose and guide, and each does its work in a class built by the wiring, so its
complexity is 3. Each new class name is unique, so `SINGLE_OWNER` style tests
need no change; build step 1 adds the new names to that test's list.

Existing limits on the design. `GateOptions` grows to 27 fields. That is a
data record, so the OO metrics do not charge it, but `envied-data` could flag it
if several functions read many of its fields together. If it does, the fix is a
second options record for goal; the cost is one module.

## Build order

The rule from `CLAUDE.md`: the first commit is the smallest change a user would
notice, with its test, and independent units run in parallel worktrees. Every
unit has a time box (60 minutes for T3, 180 for T2) and its first commit within
30 minutes.

Unit 1, the first commit, is the one step everything else waits for. It takes
under an hour.

| Unit | What the user sees | Test first (fails on `main`) |
|------|--------------------|------------------------------|
| 1 | `oo-ratchet goal src/oo_ratchet/` prints `goal: met` for the `layers` target and exits 0; on a fixture package with two forbidden imports it prints the distance, exits 0 in advise mode, 1 in enforce mode and 2 on an unknown key. This repository's `pyproject.toml` gains `[tool.oo-ratchet.goal.layers]`. | On `main`, `oo-ratchet goal ...` prints `unknown gate 'goal'` and exits 2. The test runs the real entry point `oo_ratchet.__main__.main(["goal", ...])` and a subprocess `uv run oo-ratchet goal`, and compares text and JSON with golden files. The same unit adds the ring-classification test of the module names. |

Contents of Unit 1: `GoalSpec` (layers table only), `Gap`, `Distance`, the layers
gauge, `GoalCheck`, `GoalView`, `goal/cli.py`, the `GATES` and usage edits, the
one `pyproject.toml` row. The `design`, `oo`, `coupling` and `suppressions` keys
are rejected as "not yet supported" until their unit lands, so an adopter cannot
write a target the tool silently ignores.

Wave A, after Unit 1, in parallel (each touches its own gauge and adds its check
to the validated keys):

- Unit 2: `design` and `design-advisory` gauges, `Rules.TIER0` move,
  gate-capable-only enforce rule, the layers/design overlap rule.
- Unit 3: `oo` and `coupling` gauges, with `GatePolicy.for_path` caps.
- Unit 4: `suppressions` gauge and the `allow` count.
- Unit 5: `Causes`, `Ranking`, `Remedies`, `Step`, `DefaultPlanner`, the `next`
  block, `--cause` and `--all`. Needs only `Gap`; it can use hand-built gaps.

Wave B, parallel, after Wave A units it touches have merged:

- Unit 6: `pursue.md`, `--guide`, the `.claude/commands/pursue.md` stub, the
  README and `docs/CONFIGURING.md` section.
- Unit 7: this repository's full target, `make check-goal`, and a CI step in
  advise mode (the worked example the brief names; then switch the enforce
  targets on in a following change, as `docs/CONFIGURING.md` 475-485 does for
  the design gate).

Wave C, the optional helper, parallel, none touches the network in tests:

- Unit 8: chat types, `ChatModel`, `Prompt`, `ModelPlanner`, a fake `ChatModel`.
- Unit 9: `OpenAiChat` and the registry, tested against a loopback server.
- Unit 10: `GitScratchTree` and `Proposals` (the verification loop), tested with
  the fake model on a real git repository (`GitSandbox` in `tests/conftest.py`).
- Unit 11: wiring: the `llm` keys, `--propose`, `--apply`, `--dry-run-prompt`,
  the telemetry schema, the privacy tests. Joins 8, 9 and 10.

Wave D: Unit 12, the goalpost guard (below), and the release notes naming
adopter repos as `docs/WORKFLOW.md` requires for any change an adopter sees.

Goalpost guard (Unit 12). If `[tool.oo-ratchet.goal]` at the merge base loosened
(an `allow` rose, a target was removed, an enforce mode became advise), `goal`
prints `WARNING: target changed since <sha>` and sets `target_changed` in JSON.
It never fails the run. It exists because an agent that cannot reach the target
could edit the target. It needs a base ref, so it is optional and last.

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

Config tests (`tests/goal/test_goal_spec.py`): one test per rule in Decision 1,
each asserting the exact `GoalConfigError` text and exit 2 through the CLI:
unknown check table, unknown key, wrong type, negative `allow`, unknown rule, a
rule in two targets, a rule `layers` covers, `enforce` on `design-advisory`, no
target at all. A test that an adopter pyproject with a `goal` table leaves
`oo-ratchet oo --check` output unchanged.

Distance and mode: `test_met_iff_every_allow_holds`;
`test_dominates_rejects_a_trade`; `test_advise_never_fails`;
`test_enforce_fails_only_enforced_targets`; exit codes 0, 1 and 2 through `main`.

The fake planner and the verification loop (`tests/goal/test_proposals.py`), a
scripted `ChatModel` and a real throwaway git repository:

- a valid patch that clears the cause is accepted and the printed diff equals
  the tool's own diff;
- a patch that clears the cause but raises another check's count is rejected
  (`rejected-distance`);
- a patch that makes a touched file's OO metric worse is rejected
  (`rejected-metrics`);
- a patch that writes `pyproject.toml`, `.oo-baseline.json` or a path outside the
  repository is rejected before any write (`rejected-protected`);
- invalid JSON, a missing `files` key and an oversize reply are rejected
  (`rejected-reply`), retried only while `attempts` remain;
- a `verify` command that fails on the patched tree is rejected; one that fails
  on the unpatched tree makes the run exit 2;
- the real work tree is byte-identical after a rejection, an exception, and an
  accept without `--apply`; the scratch directory no longer exists;
- a dirty tree exits 2; `--apply` refuses if `HEAD` moved.

The OpenAI adapter (`tests/goal/test_openaichat.py`): a loopback
`http.server` serves `/v1/chat/completions`. Assert the bearer header is built
from the named environment variable; a 429, a 500 and a timeout become
`ChatError`; a reply over the cap is refused; the base URL comes only from
`OO_RATCHET_LLM_BASE_URL`. One opt-in live test, marked `integration` and
skipped without `OPENAI_API_KEY`, never run in CI.

Privacy and observability (`tests/goal/test_goal_privacy.py`):

- with the helper off, and with `--propose` absent, a full `goal` run opens no
  socket (`socket.socket.connect` patched to fail the test);
- a unique sentinel string placed in a source file and in the fake key never
  appears in the diagnostic log file, the telemetry database, or any stderr
  line, on accept, reject and error paths (the existing log tests,
  `tests/test_log_redaction.py`, are the pattern);
- the emitted proposal event carries only the allowlisted attributes; an extra
  attribute is dropped by the schema, as TEL-3 requires;
- `--dry-run-prompt` prints the body and sends nothing.

The repo's own gates: `make check` runs lint, type, test and the five gates on
the new modules. Unit 1's test classifies the new module names against the
layers table (the executed check above, as a test). `tests/test_gate_boundaries.py`
gets the new class names.

## Failure modes

| Failure | What happens | Exit |
|---------|--------------|------|
| `pyproject.toml` unreadable or invalid TOML | `StateError`, one-line message | 2 |
| Unknown or wrongly typed goal key | `GoalConfigError` names the keys | 2 |
| No target table | message "no target declared" | 2 |
| `layers` target but no `[tool.oo-ratchet.layers]` table | same refusal as `LayerScan` (`layers/scan.py` 165-170) | 2 |
| A source file does not parse | lists the files; no partial distance | 2 |
| Source path is not a package directory | message | 2 |
| `--propose`, tree dirty | message | 2 |
| `--propose`, helper not enabled, or key variable unset, or unknown provider | refused before any network | 2 |
| `verify` command fails on the unpatched tree | refused, names the command | 2 |
| Model HTTP error, timeout, oversize or invalid reply | proposal rejected with a reason, logged at WARNING | 1 |
| Patch names a protected or outside path, too many files, deletes a test | rejected before writing | 1 |
| Patch raises any target's count, or worsens a touched file's metric | rejected | 1 |
| A `verify` command fails or times out on the patched tree | rejected; the process group is killed | 1 |
| Scratch tree cannot be created or removed | creation failure rejects; removal failure logs WARNING and the path | 1 / 0 |
| `HEAD` moved or tree dirty at `--apply` | refused, nothing written | 2 |
| Telemetry or log write fails | ignored; never changes the result (TEL-10) | unchanged |
| Unexpected exception | logged at ERROR with traceback, then Python's traceback | 1 |

What fails closed: any condition that stops the tool knowing the answer exits
2, never 0 and never 1; any condition that stops it vouching for a patch
rejects the patch. The only paths to an accepted patch are all of: cause
cleared, no count up, no touched-file metric worse, every `verify` command
passing, no protected path.

Residual failure modes the design does not close:

- A flaky `verify` command rejects a good patch (the safe direction).
- A patch that passes every check and is still wrong. Review stays the gate.
- A cause whose fix is a trade (a plateau). The tool reports; the agent asks.
- Grouping that is too coarse (one huge cause) or too fine (many tiny ones).
  The ids and the key are data; revisit with the worked example's results.
- The existing gap: a bare crash exits 1, the same code as "not met". JSON
  consumers check for the object.

## Decisions for Jim

Each has a recommendation first, evidence where code constrains it, and the cost
to reverse. "Low" means one module or one function and no adopter has seen it.
Once adopters write `[tool.oo-ratchet.goal]` tables, config-shape and exit-code
decisions become "high".

1. **Exit code in advise mode.** Recommend: advise exits 0 even when the goal is
   not met and says `NOT MET`; only an enforce-mode target exits 1. JSON carries
   `met`. Alternative: exit 1 whenever unmet, which makes advise fail builds.
   Evidence: findings and `--shadow-check` exit 0 and `--enforce` is the opt-in
   (`DESIGN.md` 226-228, 279-281). Cost to reverse: low before release; high
   after, because adopter CI reads the code.

2. **Per-target enforce, answering the brief's open question.** Recommend: yes,
   one mode per check table, with `design` split into `design` (gate-capable
   rules) and `design-advisory`. Alternative: one mode for the whole goal.
   Cost to reverse: high after release (the config schema, with unknown keys as
   errors).

3. **Refuse enforce on advisory rules.** Recommend: `mode = "enforce"` on
   `design-advisory` is a config error, because those rules are right 10% to 67%
   of the time. Alternative: allow it and let adopters accept the noise.
   Evidence: precision table `DESIGN.md` 290-310; `enforcement/output.py` 43-51
   already blocks only gate-capable keys. Cost to reverse: low (delete one
   validation).

4. **Distance ignores baselines.** Recommend: a baselined violation still counts
   as a gap, since the baseline is a guard and the goal is a destination.
   Alternative: count only gaps not in the baseline, which makes "done" equal
   "no regression" and defeats the brief. Evidence: baselines are per gate and
   shrink-only (`docs/LAYERS.md` 34-37). Cost to reverse: medium (changes
   reported distance for adopters with baselines).

5. **Config home and shape.** Recommend: `[tool.oo-ratchet.goal.<check>]` tables
   in `pyproject.toml`, validated with unknown keys as errors. Alternatives: a
   separate file, a named profile. Evidence: `coupling/config.py` 66-69,
   `layer_config.py` 23-25; no reader validates the parent table
   (`sources.py:142`, `telemetry_settings.py:6,52`). Cost to reverse: high after
   release.

6. **Command spelling.** Recommend: `oo-ratchet goal` as a sixth gate name,
   matching every existing command, with `--guide` for the pursue text.
   Alternative: noun-verb (`goal status`, `goal pursue`). The CLI standard asks
   for noun-verb (CLI-2) and requires your approval of the command map (CLI-4),
   and forbids keeping old spellings as aliases (CLI-3). Cost to reverse: low
   before release, a breaking rename after.

7. **How `/pursue` is delivered.** Recommend: instructions packaged in the tool
   and printed by `goal --guide`, with a three-line `.claude/commands/pursue.md`
   stub in each repo. Alternatives: a Claude plugin, an MCP tool, text written
   into `CLAUDE.md` (forbidden by `tool-enable-disable.md` 2.1). A future
   `enable` verb could deposit the stub. Cost to reverse: low.

8. **The model never ranks.** Recommend: ranking is deterministic and model-free;
   the model only proposes a patch for the cause the ranking picked.
   Alternative: let the model choose what to work on. Cost to reverse: low to
   medium (the `Planner` Protocol allows it later, at the price of golden tests).

9. **LLM transport.** Recommend: plain HTTP with `http.client` against the chat
   completions endpoint, behind `ChatModel`. Alternatives: the OpenAI SDK as an
   optional extra (the `langlearn-imagegen` pattern), DSPy. DSPy is not used
   anywhere in the Punt Labs tree (Decision 8 lists exactly what was searched).
   Evidence: one runtime dependency today (`pyproject.toml` line 9); adopters
   install this as a dev dependency. Cost to reverse: low, one adapter.

10. **Egress controls.** Recommend: three consents (`enabled` in config,
    `--propose`, key variable set), the base URL only from an environment
    variable, `exclude` globs, `--dry-run-prompt`. Alternative: allow `base-url`
    in the repository for convenience, which lets a pull request redirect the key
    and the source. Cost to reverse: low.

11. **Patch form and scope.** Recommend: the model returns whole files; the tool
    computes the diff; `--propose` needs a clean tree and never commits;
    `--apply` writes the work tree only. Alternative: a model-written unified
    diff, which fails often on hunk positions. Cost to reverse: low.

12. **What "accepted" means.** Recommend: cause cleared, no target count up
    (dominance, not a sum), no touched-file metric worse, repository `verify`
    commands pass, no protected path. Alternative: accept when the total fell,
    which allows trading a Tier 0 for fifty Tier 1 findings. Cost to reverse:
    low.

13. **Goalpost guard.** Recommend: add it in the last unit as a warning, not a
    failure, so an agent that loosens `allow` is visible. Alternative: skip it
    and rely on review. Needs a merge base, so it is optional. Cost to reverse:
    low.

14. **Advise mode on the four existing gates.** Recommend: do not add it in this
    work. Goal mode satisfies "every check advises or enforces" inside the
    goal; add a `mode` key to `oo`, `coupling`, `suppressions` and `layers` as a
    separate change, defaulting to today's enforce so no adopter's exit codes
    move. The brief's rule says every check, so this is the one place the design
    delivers less than the wording on day one. Cost to reverse: low.

15. **Ranking order.** Recommend: enforce-mode causes first, then tier, then
    gaps cleared, then fewest modules touched. Alternative: tier first
    regardless of mode. Evidence: the shadow verdict is tier-ordered
    (`DESIGN.md` 256-264). Cost to reverse: low.

Recommendation for proceeding: unless Jim answers otherwise, implementation
starts with Unit 1 once these are ratified; none of it needs a gate to wait
longer than that unit's hour.

## Criteria map

| Contract criterion | Section |
|--------------------|---------|
| One design document, no code, only this file | the whole file; nothing outside `docs/architecture/goal-mode-design.md` changed |
| Design to the product brief | all sections; the brief's five user outcomes map to Decisions 1, 2, 4, 5, 6 and 8 |
| (1) Target and declaration in `[tool.oo-ratchet]`, unknown keys are errors | Decision 1 |
| (2) Distance over existing gates and `(rule, module, symbol)` keys, tiers, advise/enforce | Decisions 2 and 3 |
| (3) Command line, exit codes 0/1/2, text and `--json`, the pursue command | Decisions 4 and 5 |
| (4) Grouping into causes and deterministic ranking | Decision 6 |
| (5) Planner Protocol in the application ring, model-free default, LLM adapter | Decisions 7 and 8 |
| LLM adapter: OpenAI first, provider-neutral Protocol, cryptd and langlearn study, DSPy confirmed or refuted, DSPy/SDK/HTTP tradeoffs, verification loop, opt-in, logging and telemetry standards | Decision 8 |
| Classical theory, adopted and rejected, mapped to classes | "Goal-driven agent theory" |
| Ring placement for every new module, passes the repo's own gates | "Ring placement and the repo's own gates" |
| Build order with a first step a user would notice and its test | "Build order" |
| Test plan: golden ranking, fake planner, verification loop | "Test plan" |
| Failure modes and what fails closed | "Failure modes" |
| Numbered decisions for Jim, recommendation first, evidence, cost to reverse | "Decisions for Jim" |
| Terms in plain words; which docs and code were read | "Terms in plain words"; "What this document covers and what was read" |
