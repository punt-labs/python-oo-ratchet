# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`punt-oo-ratchet` (PyPI) ships one CLI, `oo-ratchet`, that runs quality gates
over a Python package. A "ratchet" here is a gate that compares the current
source against a committed baseline (or a base-commit scan) and fails if
quality got worse:

- `oo`: must-improve. No OO metric regresses on a touched file and at least
  one improves, unless every touched file already meets all eight targets and
  nothing regressed. State: `.punt-labs/oo-ratchet/oo-baseline.json`, `.punt-labs/oo-ratchet/oo-audit.jsonl`.
- `coupling`: regression-only. State: `.punt-labs/oo-ratchet/coupling-baseline.json`,
  `.punt-labs/oo-ratchet/coupling-audit.jsonl`.
- `suppressions`: regression-only on the total `noqa` / `type: ignore` /
  `pylint: disable` / `pyright: ignore` / per-file-ignores count, compared to
  a fresh scan of the base tree. State: `.punt-labs/oo-ratchet/suppression-baseline.json`,
  `.punt-labs/oo-ratchet/suppression-audit.jsonl`.
- `layers`: a baseline of forbidden import edges that may only shrink. State:
  `.punt-labs/oo-ratchet/layers-baseline.json`, `.punt-labs/oo-ratchet/layers-audit.jsonl`. The four-ring table
  (entry/adapters/application/domain) is `[tool.oo-ratchet.layers]` in
  `pyproject.toml`; `make check-layers` runs the gate.
- `design`: advisory; `design list` and `design diff` exit 0 on findings, bad
  input exits 2. `design diff --base-ref REF` compares findings at the merge
  base of REF and HEAD with the working tree; `design check --base-ref REF`
  does the same and exits 1 on an added finding of a gate-capable rule.
  `make check-design` runs `design check` on this package. No state files.
- `goal`: reports how far the package is from the target in
  `[tool.oo-ratchet.goal.*]`. This repository declares a table for every check.
  `make check-goal` runs `goal show` and CI runs it. Only the enforced target
  (`layers`, 0 gaps) exits 1. An advise target over its allowance prints NOT MET
  and exits 0, so no test or CI step fails on one. The allowances are in
  `pyproject.toml` and only tighten; `goal show --base-ref REF`, which CI runs,
  warns when one loosened. `tests/goal/test_goal_self_target.py` pins the layers
  allowance at 0 and `layers` as the only enforced target; no test checks the
  advise allowances (design, design-advisory, oo, coupling, suppressions).
  Raising any `allow` is forbidden by the guide. No state files.
  Causes are ranked by size: each gap's distance over its limit, weighted by
  tier (`TIER_WEIGHT` in `core/domain/causes.py`), with enforced checks first.
  The small-class findings of one package are one cause,
  `design:small-classes:<package>`. An advisory finding that is right as it is
  gets a record in the `reviewed` list of `[tool.oo-ratchet.goal.design-advisory]`
  (`docs/CONFIGURING.md`, "Recording a Reviewed Design Finding"); it is then not
  counted or ranked, and `goal show --base-ref` warns when the list grew.
  `goal propose` is the model advisor; without `--cause` it also reviews three
  code smells that need a reader, and `goal propose --shortlist` lists those
  places and sends nothing.

All state files live in `.punt-labs/oo-ratchet/` under the repository root, never
in the project root. A run moves a legacy root file (`.oo-baseline.json` and the
like) into it by itself.

`docs/REFERENCE.md` is the specification of every rule, metric, verb and option (the
`layers` gate is in `docs/LAYERS.md`, the `design` check in `docs/DESIGN.md`);
read the section for the gate you are changing before changing it.
`docs/CONFIGURING.md` is how a user sets a repo up, and `README.md` is the
short user-facing overview that links them. The formal
model is `docs/ratchet.tex`. The policy enforced is punt-kit's
`lang-rules/python/python-oo-adoption.md`.

## Workflow

`docs/WORKFLOW.md` is how work moves here: Linear backlog, one PR per unit,
local review, a demo through the `oo-ratchet` CLI, the merge gate, and the
close-out with a beadle recap email, a vox notice and lux tables. Read it
before writing code.

@docs/WORKFLOW.md

## Commands

Always use `make` targets; Python 3.13+, managed by `uv`.

```bash
uv sync
make check            # lint type test check-oo check-coupling check-suppressions
                      # check-layers check-design check-goal
make lint             # ruff check + ruff format --check (src tests evals)
make type             # mypy --strict on src+tests, pyright on src+tests+evals,
                      # plus a separate mypy run per evals/design/*/{bad,good}
make test             # full suite: pytest -m "" (includes real-git `slow` tests)
uv run pytest tests/oo/test_oo_cli.py::TestVerbOptions -m ""  # one class
uv run pytest -m slow                     # only the real-git tier
uv run pytest tests/design/test_design_evals.py  # design eval harness
```

Tests marked `slow` (module-level `pytestmark`) drive real throwaway git
repositories through `GitSandbox` in `tests/conftest.py`. An autouse fixture
points `HOME` at a scratch directory so the CLI's log and telemetry never touch
the real home directory. A passing run deletes its scratch output, also under
`--basetemp`; of failed runs only the newest is kept, except that a failed
`--basetemp` folder stays until `make scratch` finds it over a day old. That target
empties `~/.cache/punt-oo-ratchet/tmp` only and runs before every gate and release
target, so put a `--basetemp` folder there. Every test file under `tests/` is collected by pytest;
there is no uncollected test directory.

## The package ratchets itself

`make check-oo`, `check-coupling`, `check-suppressions`, `check-layers` and `check-design` run this package's
own gates over `src/oo_ratchet/` only (not `tests/` or `evals/`). Without
`--base-ref`, `check-oo` and `check-coupling` compare the working tree against
the merge base of `origin/main` and `HEAD`, so on a clean `main` they see no
touched files and pass trivially. Uncommitted edits to tracked files are
checked; a new, untracked module is not checked until it is staged.

Consequences for any change under `src/oo_ratchet/`:

- No OO metric may regress on any touched file, and at least one metric must
  improve on at least one touched, already-baselined file (other touched files
  may stay level), unless every touched file already meets all eight targets
  and nothing regressed. New files must meet the targets below; a change that only
  adds files passes by meeting them, with no improvement needed elsewhere.
  After editing, run `make update-branch` ("Workflow commands" below) and
  commit the rewritten baseline and audit files with the source change. `oo check` requires the in-tree baseline to equal the current
  scores.
- `check-design` runs `design check --base-ref <base>` and exits 1 when
  the change adds a finding of `layer-import`, `unlayered-module`,
  `thick-entry`, `size-cap`, `stateless-single-method` (which the adapters
  and entry rings exempt unless the tree names the class only to call `Name.method(...)`), `hollow-class`, `split-class`, `private-bundle`,
  `near-copy`, `empty-subclass`, `thin-wrapper` or `misplaced-class`.
  Existing findings do not fail, nor does an existing class that becomes
  misplaced. The help of `design check` builds its rule list from
  `Rules.GATE_CAPABLE` (`core/domain/findings.py`); a new gate-capable rule is
  added there and in `docs/REFERENCE.md` and `docs/DESIGN.md`. The
  default base is `origin/main`; CI uses the merge base on a PR and `HEAD~1`
  on main. The `--base-ref` scan reads the working tree, so uncommitted files count.
- `check-layers` fails on a layer-import edge not in
  `.punt-labs/oo-ratchet/layers-baseline.json` (the four-ring table is
  `[tool.oo-ratchet.layers]` in `pyproject.toml`). This package's baseline is
  empty: it has no forbidden edge. `make update-layers` only drops retired
  edges, so fix a new forbidden import. Two reviewed changes may add rows, both
  through `make update-layers LAYERS_UPDATE="--allow-config-change --source
  <ref>"`: adopting a domain module's IO edges, and tightening the policy so that
  imports already in the base code become forbidden. In that pull request CI
  runs `layers check --allow-config-change` with the merge-base `--base-ref`, and the
  one merge commit's `push: [main]` run needs the flag with `--base-ref HEAD~1
  --require-base --tripwire`; it comes off both afterward (`docs/LAYERS.md`,
  "Adopting Domain Purity Edges"). Widening the table, or moving a module outward
  or out of `domain`, needs the same flag.
- `check-suppressions` compares the total suppression count (`noqa`,
  `type: ignore`, per-file-ignores, ...) with the base tree's total. Adding one
  fails the gate unless the same change removes another.
- On a pull request, CI passes `--allow-no-improvement` to the OO gate only
  for `release/*` and `post-release/*` branches. On pushes to `main` it runs
  `check` of `oo`, `coupling`, `suppressions` and `layers` with `--base-ref HEAD~1
  --require-base --tripwire`, the OO gate also with `--allow-no-improvement`,
  `design check` with `--base-ref HEAD~1` and `goal show` with `--base-ref HEAD~1`.
- Loosening is only through audited verbs (`relax --file FILE --justify TEXT`,
  `rebaseline --file FILE --reason TEXT`, `rebaseline --reason TEXT`). Writes refuse under
  `GITHUB_ACTIONS=true` without `--allow-ci-write`.

OO targets new code must meet, all eight (`src/oo_ratchet/oo/thresholds.py`,
tabled in `docs/REFERENCE.md` under "Targets and Counting Rules"): encapsulation ratio
>= 1.0, longest signature <= 5 parameters, max complexity <= 10, complexity
excess <= 5 (the sum, over a module's functions, of complexity above 5, for
each 100 code lines; a module of 100 lines or fewer counts as 100),
at most 400 code lines per module, no explicit `__init__` on non-dataclass
classes, no public `self.x` assignments, and `from __future__ import
annotations` in every module. Module size, the longest signature, complexity
excess and max complexity are ceilings: a move that stays at or under the target is neither a
regression nor an improvement. Module shape (classes per module,
methods versus functions) is not gated; keep cohesive code together rather
than splitting it to shrink files. Classes here construct in `__new__` with
private, class-level-annotated `_fields` instead of `__init__`. Follow that
pattern.

## Workflow commands

Every repeated step is a make target that runs as one plain command. Run the
target; do not compose the shell by hand, set variables in front of a command
or wrap it in `env`. A step you find yourself repeating without a target gets
one, with a test in `tests/test_makefile.py`. For a worktree, run the target
with that worktree as the directory: `make -C <worktree> <target>`.

```bash
make check-branch              # every gate as CI runs a PR, against the merge base, niced
make check-gates               # lint, types and the gates; no test suite
make check-wheel               # install the built wheel alone and gate a sample project
make update-branch             # rewrite the OO and coupling baselines against the merge base
make review                    # qodo review against the merge base
make wait-quiet                # wait until the load lets the suite fit a release
make pr-wait PR=N              # wait up to 30 minutes for a PR's checks
make release-dry VERSION=X.Y.Z # update sibling checkouts and the release clone, show the plan
make release VERSION=X.Y.Z
make release-resume VERSION=X.Y.Z FROM=release-pr
```

## Architecture

- `__main__.py` holds the Typer command tree `app`, `oo-ratchet <noun> <verb>`:
  one noun per gate (each gate's `cli.py` defines its `app`), plus `status`
  (`status/`), `enable` and `disable` (the agent guide, marker, import line,
  permission rules, plugin switch and opt-out file, at local or project scope:
  `setup/guide.md`; `scope.py`, `importline.py` and `enablestate.py` in
  `core/domain`; `enablement_plan.py` and `grants.py` in `core/application`;
  `enablement.py` and `checkout.py` in `core/adapters`), `install` and
  `uninstall` (`setup/`, whose `plugin.py` runs `claude` through the `Shell`
  port and registers the marketplace by its HTTPS URL), `doctor` and `version`. `main(argv)` runs it. Bare `oo-ratchet` prints help and exits 0;
  `-h` answers at every path. A usage error prints `oo-ratchet: error: <message>`
  on stderr and exits 2 (under `--json`, stdout holds `{"error": ...}`); Ctrl-C
  exits 130, SIGTERM 143 and SIGHUP 129, each after cleaning up
  (`core/adapters/stopsignals.py`). `cli_verbs.py` holds `Noun` (a noun without a verb is a usage
  error naming its verbs), `Verb` and `GateVerbs`; `cli_options.py` the options
  verbs share; `cli_run.py` the global flags `--json`, `-v`, `-q` (`Settings`,
  given before the noun or after the verb), the output (`Output`: one JSON
  value under `--json`) and `Invocation`, which opens the diagnostic log
  (`logging_config.py`, via `punt-observe`) and records the usage event
  (`usage.py`). `commands.py`'s `COMMANDS` (the `GATES` of `gates.py`, which
  are `oo`, `coupling`, `suppressions`, `design`, `layers` and `goal`, plus
  `status`, `enable`, `disable`, `install`, `uninstall` and `doctor`) are the commands that record a usage event. Adding a gate means
  adding it to `GATES` and adding its noun to `__main__.py`.
- `gate_command.py` and `gate_options.py` are the one run every gate verb but
  `design`'s makes: build the options from the verb's values, refuse paths
  outside the repository (`core/adapters/containment.py`), pick the mode, run,
  print.
- `core/` holds what the gates share, in three rings. `core/domain` is pure
  rules: metrics and verdicts, gaps, causes and ranking, goal specifications,
  and the layer table, layer edges, module index and project-class types.
  `core/application` is operations over ports: check, update, reconcile, waive,
  edge and tally operations, the goal checks and the advisor's planning.
  `core/adapters` is git, JSON and audit files, the per-gate wiring (`oogate`,
  `metricgate`, `tallygate`, `edgegate`), state files, views and the model
  client. The commit-history reader, which `design list` uses for
  `shotgun-surgery`, is `core/domain/commitgraph.py`, `cochange.py` and
  `cochangepolicy.py` with `core/adapters/commitlog.py` and `commithistory.py`;
  `design list` fails when git fails.
  A git worktree of a base commit is made only by `core/adapters/scratchtree.py`,
  in a temporary folder that `scratchfolder.py` holds by a lock. A registered one
  whose lock is free belongs to a killed run, and the next checkout removes it.
  The `suppressions` gate unpacks an archive instead (`tallyrepo.py`); SIGKILL
  leaves that folder behind.
  Which names of a method are its instance has one reader in `core/domain`,
  shared by the coupling gate and the design rules: `receiver.py` over
  `namescope.py` (the names a scope binds) and `allocation.py` (new instances),
  with `instance_exprs.py` for the expressions they reach.
  `goal propose`'s smell review has its shortlist rules in `core/domain`
  (`smell_shortlist.py` and the modules it calls), its asking in
  `core/application/smellreview.py`, and its wiring and output in
  `core/adapters/smellsession.py` and `smellview.py`.
- Each gate subpackage holds its `cli.py` and what measures the tree: `oo/`
  (`thresholds.py` holds the targets), `coupling/`, `suppression/`. A ceiling
  metric (`module_size`, `max_params`, `complexity_excess`, `max_complexity`,
  `efferent_coupling`, `public_names`, `max_lcom`, `avg_lcom`) ranks every value under its
  target the same.
  `core/application/update.py` adds missing baseline rows on a scoped `update`.
- `design/` is the advisory scanner: rule modules (`*_rules.py`,
  `middle_man.py`, `tag_switch.py`, `layers.py`) emit findings over the
  syntactic class index in `core/domain`; the `shadow_*` modules implement
  `design diff` and `design check` by scanning the merge base in a detached temporary worktree and
  comparing finding multisets keyed by `(rule, module, symbol)`.
- `layers/` scans import edges and implements `layers suggest`; its baselined gate is
  `core/adapters/edgegate.py` over `core/application/edgeops.py`.
- `goal/` holds the `goal` verbs and `improve.md`, the guide `goal guide`
  prints; `doctor/` checks the installation.
- Source selection is shared by all gates: `gate_options.py` parses `src` and
  `--namespace`; `sources.py` reads the `[tool.oo-ratchet]` `namespace` and
  `roots`, finds an unnamed package, and joins several physical roots of one
  PEP 420 namespace into one scan; `source_set.py` gives gates one interface;
  `source_history.py` and `core/adapters/tallyrepo.py` reproduce the selection at a base
  commit, with git rename pairing. Baseline keys are always repository-relative
  physical paths; import identity is the namespace plus the dotted module key.
  A tracked file that a sparse checkout leaves off the disk is read from git's
  index (`core/adapters/sparse.py`): test for a source with `Sources` or
  `SourceSelection`, never with `is_dir()` or `is_file()` alone.
- stdout carries only gate reports and `--json` output; diagnostics go to
  `~/.punt-labs/oo-ratchet/logs/oo-ratchet.log`, warnings and errors also to
  stderr. Do not use `print` (`T20` is enforced in `src/`).

## Gate behavior to preserve

- Fail closed: unreadable comparison state, git errors, parse errors and
  unresolvable bases fail the gate (or exit 2), never pass silently.
- Unknown config keys, metrics or modes in `[tool.oo-ratchet.*]` are errors.
- Baseline/audit file names and formats are a compatibility contract with
  adopter repos (vox, quarry, lux, z-spec) that switched over without
  rebaselining; the formats are documented in `docs/REFERENCE.md` ("Baseline and Audit Formats").

## Hard decision: no security restriction without approval

Do not add a security restriction to this product, and do not keep one, without
the product manager's explicit approval (ADR DES-007). That covers refusing a
plan, step, path, file, setting or request, and any list of things the product
may not touch. A rule that stops the product doing its job is a defect. If you
think a restriction is needed, say so and ask first. A review finding that asks
for one is a request to ask, not an instruction.

## Design evals

`evals/design/<case>/` holds paired `bad/loans` and `good/loans` packages, a
shared `behavior.py`, and `expected.toml` listing the `(rule, path, symbol)`
findings the design scanner must report. `tests/design/test_design_evals.py` checks
recall, precision and ordering. A known false positive stays a strict
`xfail`; do not change a fixture to hide it. Every variant uses the package
name `loans`, which is why `make type` runs mypy once per variant.

## Release

A release runs through `punt release`, never by hand: a hand edit or a
hand-pushed tag skips the plugin swap and the propagation, and the release then
fails its own verification. Run `make release VERSION=X.Y.Z` from the main
checkout. It runs `punt release` on a clean clone of `main` next to the
`claude-plugins`, `public-website` and `.github` checkouts, with a temporary
folder outside every repository (the design tests fail when it is inside one).

`punt release` runs `make check`, then bumps `version` in `pyproject.toml`,
`src/oo_ratchet/__init__.py`, `plugin/.claude-plugin/plugin.json`
(`tests/plugin/test_layout.py` fails when they differ), `install.sh` (its
`VERSION=` line) and `uv.lock`, and stamps `CHANGELOG.md`. It opens the release
PR with the plugin renamed from `oo-ratchet-dev` to `oo-ratchet` and the `-dev`
twins removed, then pushes the `vX.Y.Z` tag after that PR merges.
`.github/workflows/release.yml` refuses a tag that does not match
`pyproject.toml`, then builds, publishes to TestPyPI, verifies that wheel with
`tools/verify_testpypi.py`, and publishes to PyPI. Before and after publishing,
`tests/smoke_installed.py` gates a sample project with the installed package; CI
runs the same through `make check-wheel`. A post-release PR restores the dev plugin. Last, `punt
release` pins the release commit in the marketplace (`claude-plugins`), in
`.github/install-all.sh` and its profile README, and in the website's
`projects.json`, and verifies all of it. What it cannot write it prints as a
manual action; do those, then rerun it with `--resume-from verify`.

@.punt-labs/beadle/CLAUDE.md
@.punt-labs/biff/CLAUDE.md
@.punt-labs/ethos/CLAUDE.md
@.punt-labs/lux/CLAUDE.md
@.punt-labs/oo-ratchet/CLAUDE.md
@.punt-labs/punt/CLAUDE.md
@.punt-labs/quarry/CLAUDE.md
@.punt-labs/vox/CLAUDE.md
@.punt-labs/z-spec/CLAUDE.md

<!-- OPENWIKI:START -->

## OpenWiki

@AGENTS.md

<!-- OPENWIKI:END -->
