---
type: "Reference"
title: "State files, CI and release"
description: "Where the gates keep state, the baseline and audit formats adopters depend on, audited loosening, make targets, CI and the release flow."
tags: [state, ci, release]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T23:41:38.428Z
sources:
  - id: openwiki-source-164e2da859b5277df81c7d94
    resource: repo://.github/workflows/ci.yml
  - id: openwiki-source-4d1d392666be6dfdd7a91a2e
    resource: repo://.github/workflows/release.yml
  - id: openwiki-source-a2371d6362e5db4bc834ad03
    resource: repo://CLAUDE.md
  - id: openwiki-source-a07ffcd730be257a809b03b3
    resource: repo://docs/REFERENCE.md
  - id: openwiki-source-5b9a638a7ae319876bbe900e
    resource: repo://docs/WORKFLOW.md
  - id: openwiki-source-012f2c78e3b1446dfc35803f
    resource: repo://Makefile
  - id: openwiki-source-c8e5902f87e0ea565d7f3acc
    resource: repo://scripts/release-plugin.sh
  - id: openwiki-source-1075601fba7013359b12d81e
    resource: repo://scripts/restore-dev-plugin.sh
  - id: openwiki-source-42b5bde09dd42702637ce495
    resource: repo://src/oo_ratchet/core/adapters/formats.py
  - id: openwiki-source-7e3c7fed6d8378410b7cbb4e
    resource: repo://src/oo_ratchet/core/adapters/statefiles.py
  - id: openwiki-source-e0f6e76b8f26d92d519d84ed
    resource: repo://tests/core/test_adapters.py
  - id: openwiki-source-a32d2a174e00775e0152707b
    resource: repo://tests/core/test_statefiles.py
  - id: openwiki-source-97a56f5982ee237460abf935
    resource: repo://tests/scripts/test_release_plugin.py
  - id: openwiki-source-a10574d46567571139916b8b
    resource: repo://tests/test_state_dir.py
generated: { by: "claude-code", at: "2026-12-28T21:56:10.703Z" }
---

# State files, CI and release

The ratchet gates keep their state in files in the directory `.punt-labs/oo-ratchet/` and run those gates on this package in CI. This page covers the files and their compatibility contract, the audited operations that loosen a gate, how CI runs the gates on pull requests and on `main`, and how a release is cut.

Related pages: [The oo gate](../gates/oo.md), [The coupling gate](../gates/coupling.md), [The suppressions gate](../gates/suppressions.md), [The layers gate](../gates/layers.md). The specification of the formats is `docs/REFERENCE.md`, section "Baseline and Audit Formats".

## State files

All state files live in `.punt-labs/oo-ratchet/` under the repository root, never in the project root and not in the scanned package directory.

| Gate | Files in `.punt-labs/oo-ratchet/` | Legacy name at the repository root |
| --- | --- | --- |
| `oo` | `oo-baseline.json`, `oo-audit.jsonl` | `.oo-baseline.json`, `.oo-audit.jsonl` |
| `coupling` | `coupling-baseline.json`, `coupling-audit.jsonl` | `.oo-coupling-baseline.json`, `.oo-coupling-audit.jsonl` |
| `suppressions` | `suppression-baseline.json`, `suppression-audit.jsonl`, `suppression-relax.json` | `.suppression-baseline.json`, `.suppression-audit.jsonl`, `.suppression-relax.json` |
| `layers` | `layers-baseline.json`, `layers-audit.jsonl` | `.oo-layers-baseline.json`, `.oo-layers-audit.jsonl` |
| `design` | none | none |
| `goal` | none; the target is in `pyproject.toml` | none |

### The automatic move

Each gate's state class (`OoState`, `MetricState`, `TallyState`, `EdgeState`) runs `StateMigration` (`core/adapters/statefiles.py`) when it is built, so any gate run moves a repository's legacy root files into the directory, all nine names at once, and logs a warning to commit the moved files. There is no separate command. Three rules bound it:

- A name present in both the legacy and the new place is an error that names both paths; nothing is moved.
- A symbolic link at `.punt-labs` or `.punt-labs/oo-ratchet` is refused, so the state cannot leave the repository.
- A check that reads a base commit still holding the legacy names finds the files there (`StateFile.committed_at` reads the new path first, then the legacy name), so the pull request that moves a repository's files passes against its own base.

`StateMigration.legacy_files()` lists the legacy root files that still exist and moves nothing; `oo-ratchet doctor` uses it to warn about them. `tests/test_state_dir.py` drives these rules through the real gates in real git repositories.

The OO and coupling baselines are JSON objects keyed by repository-relative POSIX file path. Each row holds exactly that gate's tracked metrics as numbers, with no version, timestamp, cap or justification field. The suppressions baseline holds `total`, `by_category`, `by_file` and `updated_at`, and unlike the other two it is not the comparison source for `check`: the current tree and the base tree are both scanned with the current counter. The layers baseline holds forbidden import edges and may only shrink.

The audit files are append-only JSON Lines. Each write appends one object with fields such as `ts`, `commit`, `source`, `files_scored`, `files_improved`, `files_regressed`, `verdict`, `reason`, `deltas`, `removed`, `improved`, `within_limit` and `backfilled`. The `verdict` is one of `pass`, `fail`, `relaxed`, `rebaseline-files` (written by `rebaseline --file`) or `rebaseline`.

### Reading an audit log

`AuditFormat` (`core/adapters/formats.py`) decodes each OO and coupling audit line into an `AuditRecord`; waivers are found by comparing the records of the base commit's log with the working tree's (`AuditRecord.waivers_since`, keyed by `AuditRecord.key()`). Decoding fails closed, naming the line (`malformed audit entry '<line>': <why>`), on a line that is not a JSON object, a wrongly typed known field, a delta list holding a non-number, or a value nested too deeply to parse or to compare. Repairing such a list could turn a malformed line into a copy of a later waiver and mask it.

One shape is tolerated: a `deltas` value that is not a table or a list, such as a hand-written marker `"reply_delivery.py": {"new": true}` in an adopter's log. It waives nothing and is dropped from the record's deltas; the well-formed metrics of the same line are kept. The written `deltas` are kept in the record's extra fields, so the record's identity and its re-encoded line still read the line as written: a dropped marker can neither make a clean waiver look like history nor vanish when the log is rewritten.

### Compatibility contract

The baseline and audit file names and formats are a compatibility contract with adopter repositories (vox, quarry, lux and z-spec) that switched to this tool without rebaselining. The formats are documented in `docs/REFERENCE.md`. `docs/WORKFLOW.md` states the rule: change them only with a release note naming each adopter.

## Audited loosening

A gate only moves forward unless someone loosens it through an audited operation, each of which appends to the gate's audit log:

- `relax --file FILE --justify TEXT` records a waiver for one file (for the suppressions gate, a per-file ceiling in `.punt-labs/oo-ratchet/suppression-relax.json` that only the current change can use).
- `rebaseline --file PATH [--file PATH ...] --reason TEXT` is a bounded bless of named files.
- `rebaseline --reason TEXT` resets a baseline to the current snapshot.

Writes refuse under `GITHUB_ACTIONS=true` unless `--allow-ci-write` is passed. `--source` records a pull request or issue reference in the audit entry and is not authorization. After editing source, a contributor runs `make update-branch`, which runs `update-oo` and `update-coupling` against the merge base with `--require-base`, niced, and commits the rewritten baseline and audit files with the source change. The layers baseline is updated with `make update-layers`, which only drops retired edges unless extra flags are passed.

## `make` targets

`Makefile` wraps every command. `make format` runs `ruff format` over `src`, `tests` and `evals` and rewrites files; `make lint` checks without rewriting. `make check` runs `lint`, `type`, `test` and then the gate targets `check-oo`, `check-coupling`, `check-suppressions`, `check-layers`, `check-design` and `check-goal`. The gate targets run over `src/oo_ratchet/` only, not `tests/` or `evals/`. Their base comparison is set through variables: `OO_BASE`, `COUPLING_BASE`, `SUPPRESSION_BASE`, `LAYERS_BASE`, `DESIGN_BASE` (default `--base-ref origin/main`) and `GOAL_BASE`. `check-design` runs `oo-ratchet design check` and `check-goal` runs `oo-ratchet goal show`. `make check-branch` runs `make check` as CI runs a pull request, against the merge base, niced and with a temporary folder outside the repository; `make check-gates` does the same without the test suite. `test` runs `pytest -m ""`, which includes the slow real-git tier, and `type` runs mypy once per design-eval variant, then mypy on `src tests` and pyright on `src tests evals`.

Without `--base-ref`, `check-oo` and `check-coupling` compare the working tree with the merge base of `origin/main` and `HEAD`, so on a clean `main` they see no touched files and pass trivially.

## CI

`.github/workflows/ci.yml` runs on every pull request and on pushes to `main`. A `test` job runs on Python 3.13 and 3.14: it checks out with full history (the ratchets read baselines at the merge base), installs with `uv sync`, runs `make lint type test`, then one of two gate steps. A final job named `check`, the status check the `main` ruleset requires, starts after both legs and passes only when every leg succeeded. The two gate steps:

- **Pull requests (merge-base compare).** It fetches the base branch, computes the merge base and runs `check-oo` with `--base-ref <sha> --require-base`, `check-coupling`, `check-suppressions` and `check-layers` with the same flags, and `check-design` with `--base-ref <sha>`. For head branches matching `release/*` or `post-release/*`, the OO gate also gets `--allow-no-improvement`.
- **Pushes to `main` (post-merge tripwire).** It runs the gates against `HEAD~1` with `--require-base --tripwire`; the OO gate additionally gets `--allow-no-improvement`, and the design check gets `--base-ref HEAD~1`.

A final step runs `make check-goal` with `GOAL_BASE="--base-ref <base>"`, using the merge base on a pull request and `HEAD~1` on a push, so it warns when the goal target loosened but never fails for that. It then runs `uv build`.

## Release

A release runs through `punt release`, never by hand: a hand edit or a hand-pushed tag skips the plugin swap and the propagation, and the release then fails its own verification. It is started with `make release VERSION=X.Y.Z` from the main checkout. The target fast-forwards the sibling `claude-plugins`, `public-website` and `.github` checkouts, makes or updates a clean clone of `main` beside them (`../python-oo-ratchet-release-X.Y.Z`), and runs `punt release run` there, niced, with a temporary folder outside every repository. `make release-dry VERSION=X.Y.Z` does the same checkout preparation (it fast-forwards the siblings and makes or updates the clone) and then passes `--dry-run`, so only the release itself is previewed, and `make release-resume VERSION=X.Y.Z FROM=<phase>` resumes a release that stopped at a phase.

`punt release` runs `make check`, then bumps `version` in `pyproject.toml`, `src/oo_ratchet/__init__.py` (`__version__`), `plugin/.claude-plugin/plugin.json` (a test fails when they differ), the `VERSION` line of `install.sh` and `uv.lock`, and stamps `CHANGELOG.md`. It opens the release pull request on a `release/vX.Y.Z` branch, and pushes the `vX.Y.Z` tag after that pull request merges. CI lets `release/*` and `post-release/*` branches pass the OO gate without a metric improvement. A post-release pull request restores the dev plugin, and the command pins the release commit in the marketplace, `.github/install-all.sh` and the website.

The project is a hybrid (a CLI and a plugin), so a release also swaps the plugin: the working tree's manifest is `oo-ratchet-dev`, `scripts/release-plugin.sh` renames it to `oo-ratchet` and removes the `-dev` command files from the tagged commit, and `scripts/restore-dev-plugin.sh` brings them back on `main`. The marketplace installs the plugin from the tag, from an `oo-ratchet` entry in the `claude-plugins` repository whose `ref` and `version` each release updates.

`.github/workflows/release.yml` runs on `v*` tag pushes (and manual dispatch, which must still be on a tag). It has four jobs in order:

1. **build.** Validates that the ref is a `v*` tag, checks that the tag equals `v` plus the `pyproject.toml` version, then runs `uv build` and `twine check` and uploads the build as an artifact.
2. **testpypi.** Publishes to TestPyPI with trusted publishing and `skip-existing`.
3. **test-install.** Polls TestPyPI until it lists this run's files, verifies that the served SHA-256 digests equal this run's build, downloads the wheel and verifies it again, installs that wheel with no dependencies, installs its dependencies from PyPI only, and runs `oo-ratchet --help`.
4. **pypi.** Publishes the artifact to PyPI with trusted publishing.

The release recap in `docs/WORKFLOW.md` names the adopter repositories that pin `punt-oo-ratchet` and the version each pins.
