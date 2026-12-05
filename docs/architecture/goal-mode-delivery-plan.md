# Goal mode delivery plan

Status: the build plan PL-1791 followed, kept as a record. Goal mode is built,
except the command rename of ruling R12. File names below are as planned.

This plan says how goal mode (PL-1791) gets built. The ratified design is
`docs/architecture/goal-mode-design.md`; its "Build order" section lists the
units. This plan turns each unit into one Linear issue, one branch, one
worktree and one merged pull request.

## Rules for the whole plan

- Waves, not phases. Every unit with no unmet dependency runs now, in its own
  worktree and branch, and ends in a tested, mergeable state.
- A step that gates later work takes under an hour. Only Unit 1 gates.
- The first commit of every branch is the smallest change a user would notice,
  with a test that fails on `main`.
- The command-map rename of the five existing commands (ruling R12) is its own
  unit, Unit 17. It does not start until Jim says "rollout". It is coordinated
  with the five callers (vox, quarry, lux, z-spec, punt-kit) in one change.
- Every unit has a time box (T3 is 60 minutes, T2 is 180) and a first commit
  within 30 minutes. At 15 minutes without a file change, send one message. At
  30 minutes without a commit, stop the worker and respawn it on a narrower task.
- A worker never pushes, opens a PR or touches review threads. The mission
  owner does.
- Worktree paths are `.claude/worktrees/<branch>`.

## Critical path

1. **Unit 1** (PL-1795). Everything else waits for it. It is cut to the
   smallest user-visible slice: `goal show` for the `layers` target. If it has
   no commit at 30 minutes, respawn it narrower: exit codes and the `goal`
   gate first, the prompt-form text second.
2. **Unit 12** (PL-1807). The advisor wiring joins Units 5, 9, 10 and 11, and
   Unit 16 (the measurement) waits for it. Unit 10's live test runs first
   inside Wave C, because its result sets the shape of the `model` setting.

Units 2, 3, 4, 13 and 14 are off the critical path. Unit 13 needs nothing and
starts at once.

## Waves

| Wave | Units | Starts when |
|------|-------|-------------|
| 0 | 1, 13 | now |
| A | 1b, 2, 3, 4, 5 | Unit 1 merged. Units 2, 3 and 4 are built in parallel but merge in the order 2, 3, 4 (see risk 4) |
| B | 6, 7, 8 | the Wave A units each one needs have merged |
| C | 9, 10, 11, 12, 14, 16 | Unit 1 merged (9, 10); Units 5 and 9 (11); Units 5, 9, 10, 11 (12); Units 6 and 10 (14); Units 6 and 12 (16) |
| D | 15 | Units 2, 3, 4 and 5 merged |
| Rollout | 17 | Jim says "rollout", Unit 13 merged |

Unit 13 does not depend on goal mode, so it is built in Wave 0 beside Unit 1. It merges when PL-1818 has landed.

## The table

Columns: unit and title; Linear issue; depends on; wave; branch; write-set;
first failing test and the first commit the user notices; ratchet and baseline
files touched; time box in minutes; demo order. The worktree is always
`.claude/worktrees/<branch>`.

Ratchet state files are `.oo-baseline.json`, `.oo-audit.jsonl`,
`.oo-coupling-baseline.json` and `.oo-coupling-audit.jsonl`. Every unit that
adds or edits a module under `src/oo_ratchet/` runs `make update-oo` and
`make update-coupling` and commits the rewritten files. Units that touch only
tests, docs or CI touch none.

| Unit and title | Linear | Depends on | Wave | Branch | Write-set | First failing test; first commit | Ratchet files | Minutes | Demo |
|---|---|---|---|---|---|---|---|---|---|
| 1. `goal show` for the layers target | PL-1795 | none | 0 | `goal-unit-01-goal-show` | `core/domain/goalspec.py`, `gaps.py`, `distance.py`; `core/application/goalcheck.py`, `goalports.py`; `core/adapters/goalsettings.py`, `goalview.py`; `goal/gateinput.py` (layers gauge); `goal/cli.py`; `gates.py`, `__main__.py`; `tests/goal/test_goal_cli.py`, golden text file | `test_goal_show_layers_prints_goal_and_position`; `goal show` prints the goal and "Where you are", exit 0 advise, 1 enforce, 2 on bad input | all four; new modules meet the eight targets | 60 | 1 |
| 1b. `--json` and this repo's layers target | PL-1796 | 1 | A | `goal-unit-01b-json-and-self-target` | `core/adapters/goalview.py` (JSON), `pyproject.toml`, `tests/goal/test_goal_json.py`, `tests/goal/test_ring_classification.py` | `test_goal_show_json_golden`; `--json` output | all four | 60 | 2 |
| 2. design and design-advisory gauges | PL-1797 | 1 | A | `goal-unit-02-design-gauges` | `goal/gateinput.py` (design gauges), `core/domain/findings.py` and `design/shadow_keys.py` (TIER0 move), `core/domain/goalspec.py`, `tests/goal/test_goal_spec.py` | `test_enforce_on_design_advisory_is_config_error`; the config error and exit 2 | all four | 180 | 3 |
| 3. oo and coupling gauges | PL-1798 | 1; merges after 2 | A | `goal-unit-03-oo-coupling-gauges` | `goal/metricgauge.py` (oo and coupling gauges; a new module, named in the `adapters` layer in `pyproject.toml`), `goal/gateinput.py` (one `GaugeSet` method), `core/domain/goalspec.py`, `core/domain/errors.py`, `tests/goal/test_goal_oo_gauge.py` | `test_goal_oo_gauge_counts_metrics_over_target`; the `oo` key stops being rejected | all four | 180 | 4 |
| 4. suppressions gauge | PL-1799 | 1; merges after 3 | A | `goal-unit-04-suppressions-gauge` | `goal/gateinput.py` (suppressions gauge), `core/domain/goalspec.py`, `tests/goal/test_goal_suppressions_gauge.py` | `test_goal_suppressions_allow_count`; the `suppressions` key works | all four | 60 | 5 |
| 5. causes, ranking, fix list | PL-1800 | 1 | A | `goal-unit-05-causes-ranking` | `core/domain/causes.py`, `ranking.py`, `remedies.py`, `distance.py`; `core/application/goalplanner.py`; `goal/cli.py`; `tests/goal/test_ranking.py` | `test_ranking_golden`; `goal show --next 3` lists ranked fixes | all four | 180 | 6 |
| 6. improve guide and session summary | PL-1801 | 5 | B | `goal-unit-06-guide-summary` | `goal/improve.md`; `core/adapters/scratchtree.py`; `core/application/goalsummary.py`; `goal/cli.py`; `README.md`, `docs/CONFIGURING.md`, `tests/goal/test_goal_summary.py` | `test_goal_summary_since_sha_counts_gaps_closed`; `goal summary SRC --since SHA` | all four | 180 | 7 |
| 7. Claude Code plugin | PL-1802 | 5, 6 | B | `goal-unit-07-plugin` | plugin directory (layout recorded by the unit), `tests/plugin/test_layout.py` | `test_plugin_manifest_declares_improve_command`; `/oo-ratchet:improve` exists | none | 180 | 8 |
| 8. this repo's full target and CI | PL-1803 | 2, 3, 4 | B | `goal-unit-08-self-target` | `pyproject.toml`, `Makefile`, `.github/workflows/`, `tests/goal/test_goal_self_target.py` | `test_make_check_goal_target_exists_and_passes`; `make check-goal` | none | 60 | 9 |
| 9. text model port and planner | PL-1804 | 1 (types from 5) | C | `goal-unit-09-model-port` | `core/application/goalports.py` (`TextModel`, `SourceFiles`), `modelplanner.py`, `prompts.py`; `core/adapters/sourcefiles.py`; `core/domain/modelerror.py`, `plans.py`; fake model; `tests/goal/test_model_planner.py` | `test_model_planner_builds_prompt_from_fake_model`; the fake-model plan | all four | 180 | 10 |
| 10. OpenAI adapter and live test | PL-1805 | 1 | C | `goal-unit-10-openai-adapter` | `core/adapters/openaitext.py`, `pyproject.toml` (`openai`), `uv.lock`, `tests/goal/test_openai_text.py`, one integration test | `test_openai_text_sends_store_false`; adapter against a fake SDK client | all four | 180 | 11 |
| 11. proposals plan loop | PL-1806 | 5, 9 | C | `goal-unit-11-proposals` | `core/application/proposals.py`, `tests/goal/test_proposals.py` | `test_proposals_rejects_malformed_model_reply`; strict parse | all four | 60 | 12 |
| 12. advisor wiring | PL-1807 | 5, 9, 10, 11 | C | `goal-unit-12-advisor-wiring` | `goal/cli.py`, `core/domain/goalspec.py` and `core/adapters/goalsettings.py` (`llm` keys), `core/adapters/goalevents.py`, `tests/goal/test_goal_privacy.py` | `test_goal_without_propose_opens_no_socket`; `goal propose SRC`, `--dry-run-prompt` | all four | 180 | 13 |
| 13. advise mode for the four existing checks | PL-1808 | none; merges after PL-1818 | 0 | `goal-unit-13-advise-mode` | each gate's `cli.py` and options, `tests/test_advise_mode.py` | `test_oo_check_advise_mode_exits_zero_on_regression`; `mode = "advise"` exits 0 | all four | 180 | outside the order |
| 14. judge port and decisions adapter | PL-1809 | 6, 10 | C | `goal-unit-14-judge` | `core/application/goalports.py` (`Judge`), `core/domain/judgments.py`, `core/adapters/openaidecisions.py`, `goal/cli.py` (`--judge`), `tests/goal/test_judge.py` | `test_openai_decisions_maps_probabilities_to_verdicts`; `--judge` exits 2 with "no judgment configured" | all four | 180 | 14 |
| 15. goalpost guard and release notes | PL-1810 | 2, 3, 4, 5 | D | `goal-unit-15-goalpost-guard` | `core/application/goalguard.py`, `CHANGELOG.md`, `tests/goal/test_goalpost_guard.py` | `test_goalpost_guard_warns_when_allow_rises`; the warning line | all four | 60 | 16 |
| 16. first measurement of the advisor | PL-1811 | 6, 12 | C | `goal-unit-16-measurement` | `evals/goal-measurement/`, report command, `tests/goal/test_measurement_report.py` | `test_measurement_report_has_three_arms`; the report | none | 180 | 15 |
| 17. command-map rename | PL-1812 | Jim says "rollout"; 13 | Rollout | `goal-unit-17-command-map` | each gate's `cli.py`, `__main__.py` usage, `README.md`, `docs/CONFIGURING.md`, `Makefile`, CI, `tests/test_command_map.py`; plus the five callers' Makefiles and CI | `test_oo_check_verb_replaces_check_flag`; `oo-ratchet oo check SRC` works, the flag form exits 2 | all four | 180 | 17 |

## Order of the demos

A demo runs through the real `oo-ratchet` entry point, from `uv run oo-ratchet`
on this repository, before the PR opens. Each demo writes the expected output
first and includes one input the command must refuse. Each unit's demo runs on its PR head before the unit merges, and the "demo
confirmed" comment names that head, or every commit after the demo touches only
`docs/`, `tests/`, `*.md` or ratchet state files, as the merge gate in
`docs/WORKFLOW.md` requires. The checklist below is the merge order, and each
unit's demo precedes its merge. Every unit's depends-on cell is met by the units
before it: Unit 1, Unit 1b, then Units 2, 3 and 4 in that order, then Unit 5
(after Unit 1, independent of Units 2 to 4), then Wave B (Units 6, 7 and 8),
then Wave C (Units 9, 10, 11, 12, then 14 after Units 6 and 10, then 16), then
Unit 15. Unit 13 merges whenever PL-1818 has landed, at any time after Unit 1
and before Unit 17; only Unit 17 depends on it, so nothing else waits on it.
Unit 17 follows after "rollout".

1. Unit 1. `oo-ratchet goal show src/oo_ratchet/`, then a fixture with an
   unknown key (exit 2).
2. Unit 1b. `oo-ratchet goal show src/oo_ratchet/ --json`.
3. Unit 2. `goal show` on `evals/design/bad` and `good`; `enforce` on
   `design-advisory` (refused).
4. Unit 3. An `oo` target.
5. Unit 4. A suppressions `allow` count.
6. Unit 5. `oo-ratchet goal show --next 3`; `--cause` with an unknown id.
7. Unit 6. `goal summary SRC --since SHA` in a throwaway git repository.
8. Unit 7. `/oo-ratchet:improve` from a Claude Code session.
9. Unit 8. `make check-goal`.
10. Unit 9. The fake-model plan.
11. Unit 10. The adapter against a fake client. It also runs its live test by
    hand once and pastes the output.
12. Unit 11. A proposal with a malformed model reply (refused).
13. Unit 12. `goal propose SRC --dry-run-prompt`; a run without `--propose`
    opens no socket.
14. Unit 14. `goal summary SRC --since SHA --judge` exits 2 with "no judgment
    configured".
15. Unit 16. The three-arm measurement report.
16. Unit 15. A pull request that raises `allow` prints the warning.
17. Unit 17, after "rollout". The new spelling works; the old flag form exits 2.

13: merges any time after Unit 1, once PL-1818 has landed, before Unit 17. Its
demo is `oo-ratchet oo SRC --check` in both modes.

## PR loop gates for every unit

1. A test that fails on the unfixed code comes first. Record the failing and
   passing output in the commit message or the PR.
2. Every further commit passes `make lint type test`.
3. Local review until a round leaves nothing to fix: `code-reviewer`,
   `silent-failure-hunter` and `qodo review` on the full diff; `qodo review`
   alone on a small fix diff.
4. `make check` with the merge-base variables, as CI sets them:
   `make check OO_BASE="--base-ref <sha> --require-base"
   COUPLING_BASE="--base-ref <sha> --require-base"
   SUPPRESSION_BASE="--base-ref <sha> --require-base"
   LAYERS_BASE="--base-ref <sha> --require-base" DESIGN_BASE="--base-ref <sha>"`
   (the Makefile variables are `OO_BASE`, `COUPLING_BASE`, `SUPPRESSION_BASE`,
   `LAYERS_BASE` and `DESIGN_BASE`), then
   `make update-oo` and `make update-coupling` as the change requires, with the
   rewritten files in the same commit. The design CLI accepts `--base-ref` on
   `main` since PR 79; a branch cut before PR 79 uses the old flag on `design`.
5. The demo runs and the PR gets a "demo confirmed: <sha>" comment. The merge
   gate accepts a "demo confirmed" comment that names the head, or one where
   every later commit touches only `docs/`, `tests/`, `*.md` or ratchet state
   files.
6. Merge only on green CI on the exact head commit, after Devin Review has
   reported or 30 minutes have passed, with every finding fixed or answered and
   no unresolved thread. Re-check threads right before merging. Squash-merge
   with `--delete-branch`; never `--auto` and never `--admin`.
7. A change an adopter sees (Units 13, 15 and 17) carries a release note naming
   each adopter repo and the version it pins.

## Risks

1. **Unverified OpenAI facts.** Whether `store: false` is accepted, whether the
   Responses API and `client.decisions.create` answer as documented, whether
   the Decisions API keeps requests, which models reject `temperature` and
   `response_format`, and whether tiers are models or effort settings. Only
   the live test in Unit 10 settles them. It needs `OPENAI_API_KEY` and runs
   by hand. Until it runs, Unit 12 does not start its tier table.
2. **Adopter breakage from the rename.** Unit 17 changes the commands that vox,
   quarry, lux, z-spec and punt-kit call. It waits for "rollout" and ships with
   all five callers' changes. Nothing earlier in the plan changes an existing
   command or exit code.
3. **Ratchet gates on new modules.** Every new module must meet all eight OO
   targets, and every touched baselined file must improve a metric. Each unit
   reserves its last 15 minutes for `make update-oo` and
   `make update-coupling`. Parallel units rewrite the same baseline files, so
   the second to merge rebases and re-runs both.
4. **Parallel edits to shared files.** `goal/gateinput.py` holds the layers
   and design gauges and `GaugeSet`; the layer pattern `*.gateinput` claims that
   one module, and growing it regresses its own coupling baseline. Unit 3's
   gauges are in `goal/metricgauge.py` (listed by name in the `adapters` layer),
   and a later gauge module is listed the same way. Units 2, 3 and 4 add one
   method to `GaugeSet` and their keys to `core/domain/goalspec.py`. They are
   built in parallel, each in its own worktree, but they merge in the order 2,
   3, 4. Each rebases onto `main` after the previous one merges. The conflicts
   are appends of one class and one import, plus one validated key, and the
   later unit resolves them. Unit 5 edits `goal/cli.py` and the cause modules
   and merges in any order.
5. **Adopter pyproject files.** The `[tool.oo-ratchet.goal]` table is a new
   config schema with unknown keys as errors. A test proves a pyproject with a
   `goal` table leaves `oo --check` output unchanged.
6. **The SDK dependency.** Ruling R13 makes `openai` a plain dependency, so the
   five callers install it. Unit 10 tests that the domain and application rings
   import without it.

## What Jim must still do

Say "rollout" when the five callers are ready for the command-map rename
(Unit 17). Nothing else.
