---
description: "[dev] Run the ratchet gates exactly as CI runs them"
argument-hint: "[SRC]"
allowed-tools: Bash(oo-ratchet oo --check:*), Bash(oo-ratchet coupling --check:*), Bash(oo-ratchet suppressions --check:*), Bash(oo-ratchet layers --check:*), Bash(oo-ratchet design --base-ref:*), Bash(git merge-base:*), Bash(git rev-parse:*), Read, Glob
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

`SRC` is the package directory, for example `src/shop/`. If the arguments name
no source directory, use the one the repository already names: the roots and
namespace under `[tool.oo-ratchet]` in `pyproject.toml`, or the directory its
`Makefile` passes to `oo-ratchet`. If neither names one, ask the person.

## Task

CI compares your branch with the commit where its pull request's base branch
was left, not with the tip of that branch, so find that commit first. The base
branch is `main` unless the pull request targets another branch. If you do not
know the target, ask the person which branch it is. For `main`, run
`git merge-base origin/main HEAD`; for another branch `B`, run
`git merge-base origin/B HEAD`. Keep the SHA it prints. If it fails because the
remote branch is missing, tell the person to fetch that branch (for `main`,
`git fetch origin main`) and stop.

Find the branch with `git rev-parse --abbrev-ref HEAD`. On a `release/*` or
`post-release/*` branch CI passes `--allow-no-improvement` to the OO gate, so a
release branch need not improve a metric. On such a branch, add
`--allow-no-improvement` to the `oo` gate and nowhere else; on any other branch
run it without the flag. If it prints `HEAD`, the checkout is detached and the
branch name is unknown: ask the person which branch is being checked and decide
by that name; do not treat `HEAD` as a branch that is not a release.

Run each gate from the repository root, in this order, with that SHA in place of
`SHA`:

1. `oo-ratchet oo --check --base-ref SHA --require-base SRC`
2. `oo-ratchet coupling --check --base-ref SHA --require-base SRC`
3. `oo-ratchet suppressions --check --base-ref SHA --require-base SRC`
4. `oo-ratchet layers --check --base-ref SHA --require-base SRC`
5. `oo-ratchet design --base-ref SHA --enforce SRC`

Skip `layers` if `pyproject.toml` has no `[tool.oo-ratchet.layers]` table, and
say that you skipped it. A gate whose baseline does not exist yet may print the first-adoption
bootstrap verdict; report it as a bootstrap only when the gate itself prints that
verdict with exit 0. Otherwise report the gate's own status and message, even
when it fails.

Report one line per gate: pass or fail. For a failure, quote the failing rows and
the `FAIL:` lines verbatim. Exit 0 is a pass, exit 1 is a failure, and exit 2
means the input was bad (a missing source directory, an unresolvable base, an
invalid layer table): quote the message.

Change no file. Apart from that one flag, do not retry with a flag that waives a
rule. If a gate fails,
say that `/oo-ratchet-dev:improve-dev` works the fixes, and that `/oo-ratchet-dev:update-dev`
refreshes the baselines once the code is right.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.

This is the dev command: it must exercise the working tree. Before anything
else, run `oo-ratchet doctor` (the person approves it when prompted) and read
its `install` line. It must say `editable install of` followed by this
repository's root. If it says `not editable`, or names another directory, tell
the person to run `uv tool install --editable .` from the repository root and
stop. Do not take `oo-ratchet goal guide` as proof of the install: a release
prints the same guide.
