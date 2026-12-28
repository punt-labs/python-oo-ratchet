---
type: "Reference"
title: "Testing and self-ratcheting"
description: "How the test suite is organised and run, its real-git helpers and fixtures, and how the package applies its own gates to itself."
tags: [testing, fixtures, ratchet]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T23:41:38.428Z
sources:
  - id: openwiki-source-012f2c78e3b1446dfc35803f
    resource: repo://Makefile
  - id: openwiki-source-05ccef8d4cf1698187f20464
    resource: repo://pyproject.toml
  - id: openwiki-source-f0a6e7dc03522b2682f88655
    resource: repo://tests/conftest.py
  - id: openwiki-source-bbf2833733ea40b17d67b1f7
    resource: repo://tests/core_real/test_layers_equivalence.py
  - id: openwiki-source-3945437f4b1236436664d5a1
    resource: repo://tests/core/doubles.py
  - id: openwiki-source-5bab31c690ea511dd5c0b145
    resource: repo://tests/coupling/__init__.py
  - id: openwiki-source-1bbea80066bde62da46146a1
    resource: repo://tests/design/__init__.py
  - id: openwiki-source-e5ab81a6d207c92fac4a7962
    resource: repo://tests/doctor/__init__.py
  - id: openwiki-source-032c4f37cdec6b28b9b7155c
    resource: repo://tests/feature_branch.py
  - id: openwiki-source-9cf4a4de924a947766541eee
    resource: repo://tests/goal/test_goal_self_target.py
  - id: openwiki-source-63f41bd56fbd16f48c5a51d7
    resource: repo://tests/history_repo.py
  - id: openwiki-source-4d00baa2e8ea6e14fad7bbaf
    resource: repo://tests/layers/__init__.py
  - id: openwiki-source-e7aab793bc197abd47fe742d
    resource: repo://tests/oo/__init__.py
  - id: openwiki-source-f487ec0ef5e823a2a467388d
    resource: repo://tests/oo/test_oo_ratchet.py
  - id: openwiki-source-305249d74f156062a5ddca47
    resource: repo://tests/plugin/__init__.py
  - id: openwiki-source-73fa7a20bfec3bb21e342f5f
    resource: repo://tests/plugin/test_layout.py
  - id: openwiki-source-63b63c29173c2765134ff9ca
    resource: repo://tests/plugin/test_release_state.py
  - id: openwiki-source-fd022b9d6a1532f37bfaf82c
    resource: repo://tests/programs.py
  - id: openwiki-source-5a7d7c47e0a0dc488bb0c3f9
    resource: repo://tests/scripts/__init__.py
  - id: openwiki-source-9b175e8f59223bc83fb2c2fc
    resource: repo://tests/scripts/test_install.py
  - id: openwiki-source-97a56f5982ee237460abf935
    resource: repo://tests/scripts/test_release_plugin.py
  - id: openwiki-source-b5079f4729fc4a8522d26a90
    resource: repo://tests/state_files.py
  - id: openwiki-source-5997bf4ab6d14cee195f2f45
    resource: repo://tests/suppression/__init__.py
  - id: openwiki-source-6dab0f0edc604950ff9435e6
    resource: repo://tests/test_dependency_floor.py
  - id: openwiki-source-b7ad93c75758b06920c50007
    resource: repo://tests/test_docs_structure.py
  - id: openwiki-source-1db3f836efe476845d91d695
    resource: repo://tests/test_git_hooks.py
  - id: openwiki-source-94027caceb50643bad90bd68
    resource: repo://tests/test_programs.py
  - id: openwiki-source-efc0633f94f5e9c5d6670ff1
    resource: repo://tests/test_readme_guide.py
  - id: openwiki-source-a10574d46567571139916b8b
    resource: repo://tests/test_state_dir.py
generated: { by: "claude-code", at: "2026-12-28T23:41:38.428Z" }
---

# Testing and self-ratcheting

This page explains how the test suite is organised and run, which test helpers matter when writing a new test, and how the package applies its own gates to itself.

Related pages: [State files, CI and release](state-files-and-release.md).

## Running tests

Use the `make` targets. `make test` runs the whole suite as `uv run pytest -m ""`, which includes the `slow` tier. Run it serially: the suite never fans out across cores (no `pytest -n`). `make check-branch` runs `make check` as CI runs a pull request, against the merge base, niced; `make check-gates` runs lint, types and every gate the same way without the suite, for a loaded machine. Each repeated step is a make target with a test in `tests/test_makefile.py`. `make lint` runs `ruff check` and `ruff format --check` over `src tests evals`, plus `make check-docstrings` (pydoclint on Google-style docstrings) and `make check-comments` (no tracker reference in a comment or docstring), and `make format` rewrites those files with `ruff format`. `make type` runs strict `mypy` on `src` and `tests` and strict `pyright` on `src`, `tests` and `evals`, and first runs `mypy` once for each `evals/design/*/bad` and `evals/design/*/good` variant because every variant uses the package name `loans`.

Pytest configuration is in `pyproject.toml`: `addopts = "-ra -q"`, test path `tests`, and two markers. `slow` marks tests that drive real throwaway git repositories (run only those with `-m slow`), and `integration` marks opt-in tests that call a live service and need `OO_RATCHET_LIVE=1`. Every test file under `tests/` is collected by pytest.

## The layout mirrors the source

Tests sit in directories that mirror what they test. `tests/oo/`, `tests/coupling/`, `tests/suppression/`, `tests/design/` and `tests/layers/` hold the tests of the packages of the same names under `src/oo_ratchet/`; `tests/core/` and `tests/core_real/` hold the core's, `tests/goal/` goal mode's, `tests/doctor/` the `doctor` command's, `tests/status/` the `status` command's, `tests/setup/` `install` and `uninstall`'s, and `tests/incomplete_scan/` the exit-2 behaviour when a gate cannot read all its input. `tests/plugin/` tests `plugin/`, and `tests/scripts/` tests `scripts/` and `install.sh`. Tests of root-level modules (the command tree in `test_cli_contract.py`, `test_cli_verbs.py` and `test_dispatcher.py`, logging, telemetry, source selection, the state directory, base-ref messages in `test_base_ref_message.py`), the shared helpers (`conftest.py`, `layers_repo.py`, `feature_branch.py`, `history_repo.py`, `gate_runs.py`, `design_runs.py`, `state_files.py`), the checks that scan `src/` as a whole and the documentation checks stay in `tests/` itself.

## Real git, not mocks

The merge-base gates read the baseline committed at the base commit, so they can only be tested faithfully against a real commit graph. `GitSandbox` in `tests/conftest.py` is a throwaway git repository created in `tmp_path`. It configures a test identity and no commit signing, writes files, commits everything and returns the hash, adds a real submodule, and can run arbitrary git commands, for example to seed a `refs/remotes/origin/main` pointer without a real remote. The `git_sandbox` fixture creates one, and the `repo` fixture wraps it in `LayersRepo` (`tests/layers_repo.py`), a repository whose `app.kernel` imports `app.service`, a layer violation. Modules that drive these repositories set the `slow` marker with a module-level `pytestmark`.

Every external program a test starts (`git`, `make`, `uv`, `sh`, `bash`, `shellcheck`) is started by its full path from `program(name, env)` in `tests/programs.py`. It searches the `PATH` a subprocess would search, the given environment's when the call passes one and this process's otherwise, and raises `FileNotFoundError` when the program is missing, as `subprocess` does. A match found under a relative `PATH` entry is returned as an absolute path, so it names the same file when the test runs it from another working directory (`tests/test_programs.py`). That is why the tests need no `S607` lint ignore.

The OO gate's `GitFixture` in `tests/oo/test_oo_ratchet.py` turns off `maintenance.auto` and `gc.auto` in its repositories: git 2.47 and later run auto-maintenance detached after a commit, and its lock file appearing and vanishing made copying the sandbox with `shutil.copytree` fail intermittently.

Two helpers build on `GitSandbox`. `Branch` in `tests/feature_branch.py` commits a package on `main` with its baseline (or without one), points `refs/remotes/origin/main` at it, starts a `feature` branch and runs one gate's verbs through `oo_ratchet.__main__.main`; its `SHAPES` table gives the `oo` and `coupling` gates a module generator each (a function of chosen complexity, a module of chosen import count). `tests/test_check_no_base_row.py` and `tests/test_check_base_selection.py` use it to prove that `check` compares a file of the base tree with its scores there even when the base baseline has no row for it, and treats a file as new only when the base tree's own selection does not hold it. `HistoryRepo` in `tests/history_repo.py` commits chosen sets of files a chosen number of times, with renames, branches and merge commits, for the commit-history tests (`tests/core_real/test_commit_graph.py`, `test_commit_history.py`) and the `shotgun-surgery` rule (`tests/design/test_shotgun_surgery.py`).

`tests/test_git_hooks.py` runs the gates from real `pre-commit` hooks: git hands a hook variables that point at the index being committed, and a gate that checks a base commit out in a scratch directory must not hand them on. `tests/test_unbuildable_tree.py` gives every gate a module nested too deeply for Python to build its syntax tree, with each size measured on the running interpreter, because the depth Python can build differs between builds.

A session fixture, `separate_project`, makes the scratch root its own repository when `TMPDIR` lies inside a checkout, so that checkout's `pyproject.toml` is not read as a test package's policy.

## The private HOME fixture

An autouse fixture, `private_home`, points `HOME` at a scratch directory made outside any test's repository, clears the telemetry environment variables and restores the root logger's handlers afterwards. Without it the command's diagnostic log and usage capture, which write under `~/.punt-labs/oo-ratchet`, would touch the real home directory. A test in `tests/goal/test_goal_self_target.py` checks that command-line launch records land in the private home.

## Test layers in `tests/core` and `tests/core_real`

- `tests/core` tests the shared core with in-memory ports. `tests/core/doubles.py` provides fakes (for example `FakeHistory`, holding refs, baselines and audit logs) and policy builders (`oo_policy` and a regression-only `coupling_policy`), so operations run with no git and no filesystem.
- `tests/core_real` runs gates end to end against real repositories and compares them with recorded answers. `test_layers_equivalence.py` runs `oo-ratchet layers <verb>` step by step through `oo_ratchet.__main__.main`; each step's exit code, output and state files, with timestamps, commit hashes and the repository path masked, must equal `layers_golden.json`, and each step states the exit code it expects. The golden file records the output of the implementation the core replaced; the old and new code agreed on all 61 steps before the old code was deleted. When the command line moved to noun-verb form every step kept its exit code and state files; only the advice text (`layers update` instead of the old flag) and the usage-error text changed. Other golden files sit beside it for the coupling, design and OO gates.

## State directory tests

`tests/test_state_dir.py` runs the real gates in real git repositories to prove that state is written to `.punt-labs/oo-ratchet/` with a clean project root, that legacy root files move on any gate run (one run moves every gate's files), that a file in both places is an error naming both, that a symlinked state directory is refused, and that a check reads a base commit still holding the legacy names. Tests that seed baseline or audit files call `write_state` in `tests/state_files.py`, which writes into the state directory, and `tests/layers_repo.py` creates the directory before it commits.

## Dependency floor

`tests/test_dependency_floor.py` reads typer's `>=` floor from `[project].dependencies` in `pyproject.toml` and requires it to be at least 0.28.0. `main` catches `typer.TyperException`, which typer added in 0.28.0; with an older typer every usage error crashed with `AttributeError` and exited 1 instead of 2, so a floor below it fails here rather than in an adopter's lock.

## Goal and advisor tests

`tests/goal/` covers goal mode. `fake_openai.py` is a loopback HTTP server that answers like the OpenAI Responses API, so tests run the real command and the real SDK with no network. `scripted_model.py` and `propose_support.py` help drive the advisor flows, `smell_support.py` parses throwaway source for the smell shortlist tests (`test_mysterious_names.py`, `test_explaining_comments.py`, `test_alternative_classes.py`, with the review itself in `test_goal_smells.py`), and `test_openai_live.py` is skipped unless `OO_RATCHET_LIVE=1` and a key are set. See [The goal advisor](../goal/advisor.md).

## Design evals

`evals/design/<case>/` holds paired `bad/loans` and `good/loans` packages, a shared `behavior.py` and an `expected.toml` listing the `(rule, path, symbol)` findings the design scanner must report. `tests/design/test_design_evals.py` checks recall, precision and ordering. A known false positive stays a strict `xfail`; a fixture is not changed to hide it. There are twenty-two cases. `tests/design/test_smell_coverage.py` requires the coverage table of `docs/DESIGN.md` to name every design rule and every smell of the catalogue. The evals do not change production gates, and the self-ratchets scan only `src/oo_ratchet/`. See [The design check](../gates/design.md).

## Documentation tests

`tests/test_docs_structure.py` keeps the README and the guides in shape: the README is at most 220 lines, has the required sections in order (Quick Start, Features, What It Looks Like, Commands, Setup, Documentation, License), uses Title Case for every H2-and-below heading outside fenced code (a fence closes only on the same marker, backticks or tildes, at least as long as its opener), has no development section, follows the badge standard, and links the docs. Each guide under `docs/` must have a table of contents, README links to repository files must be absolute, and relative links must resolve. The root `DESIGN.md` must index every ethos ADR in `.punt-labs/ethos/adrs/` as a `## DES-NNN: Title` heading, one per record and none to spare; a record that is not `*.yaml`, or that uses a YAML form the test does not read, fails with a message naming it. `tests/test_readme_guide.py` keeps `docs/CONFIGURING.md` true: every `oo-ratchet` command in its bash blocks must name a real gate, one of its verbs, and only flags that verb's help lists, and the guide must cover the adoption path. `tests/plugin/test_layout.py` checks the plugin files; see [The plugin and improve command](../plugin/improve-command.md).

## Plugin, script and doctor tests

`tests/plugin/test_layout.py` pins each of the eight commands' `allowed-tools` exactly, that only `setup`, `update` and `improve` may hold an `update` verb, that no command pre-approves or mentions `relax` or `rebaseline`, that every `oo-ratchet` command a body names is real with flags its verb has, that each `-dev` twin is its command with follow-ups renamed into the `/oo-ratchet-dev:NAME-dev` namespace plus the rule that runs `oo-ratchet doctor` and reads its `install` line (the twin tests are skipped on the tagged release commit, which has no twins, and the other layout tests accept either state), that `setup` never gives an unclassified module a ring, that `check` waives the must-improve rule only on release branches and runs `goal show` after the gates as CI does, that the plugin README's table shows each command with the arguments its `argument-hint` gives, that `improve` takes a `SRC` argument, that the improve loop's guide asks the advisor before the ranking, and that the release sections of `CLAUDE.md` and `docs/WORKFLOW.md` name every version file (`pyproject.toml`, `src/oo_ratchet/__init__.py`, `install.sh`, `uv.lock`), say a release runs "through `punt release`" and say "never by hand". `tests/plugin/test_release_state.py` runs the release swap on a copy of the tracked files and then the layout tests on the result, so a test that reads a `-dev` file fails before a release does. `tests/scripts/test_release_plugin.py` builds a throwaway dev-state git repository from the real production commands (so it also passes on the swapped release commit) and runs the release and restore scripts in it. `tests/scripts/test_install.py` runs `install.sh` in a scratch home against stub `uv`, `claude`, `ssh`, `python3` and `oo-ratchet` commands. `tests/doctor/` tests the checks, the report and the command's exit codes, and `tests/core/test_statefiles.py` tests `StateMigration.legacy_files()`.

## The package ratchets itself

The package runs its own gates on `src/oo_ratchet/` through `make check-oo`, `check-coupling`, `check-suppressions`, `check-layers`, `check-design` and `check-goal`. To check a branch exactly as CI does, compute the merge base with `git merge-base origin/main HEAD` and pass it to each target (`OO_BASE`, `COUPLING_BASE`, `SUPPRESSION_BASE` and `LAYERS_BASE` get `--base-ref <sha> --require-base`; `DESIGN_BASE` and `GOAL_BASE` get `--base-ref <sha>`). Consequences for a change under `src/oo_ratchet/`:

- No OO metric may regress on a touched file and, unless every touched file already meets all eight targets, at least one must improve. New files must meet the targets.
- After editing, run `make update-branch` (which runs `update-oo` and `update-coupling` against the merge base) and commit the rewritten baseline and audit files with the source change.
- Adding a suppression fails the suppressions gate unless the same change removes another.
- A forbidden import cannot be baselined: fix the import.
- New classes construct in `__new__` with private, class-level-annotated fields rather than `__init__`.

`tests/goal/test_goal_self_target.py` pins this repository's goal. It checks that the `make check-goal` target exists, passes and is a dependency of `make check`; that every supported check has a goal table with a valid mode and that the advisory table is never enforced; that `layers` stays enforced at 0 and is the only enforcing target; that every enforced target is met; that CI runs `check-goal` on pull requests and on `main` and passes it the base; and that an unmet enforced target exits 1 and says it is not met, the same gap in advise mode exits 0 and still says it is not met, and no gap in enforce mode exits 0.
