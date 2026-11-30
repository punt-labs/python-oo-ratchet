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

CI compares your branch with the commit where it left `main`, not with the tip
of `main`, so find that commit first. Run `git merge-base origin/main HEAD` and
keep the SHA it prints. If it fails because `origin/main` is missing, tell the
person to run `git fetch origin main` and stop.

Run each gate from the repository root, in this order, with that SHA in place of
`SHA`:

1. `oo-ratchet oo --check --base-ref SHA --require-base SRC`, with
   `--allow-no-improvement` added when the current branch matches `release/*`
   or `post-release/*`. Get the branch name from `git rev-parse --abbrev-ref HEAD`.
   CI adds that flag on those branches, so this step must too.
2. `oo-ratchet coupling --check --base-ref SHA --require-base SRC`
3. `oo-ratchet suppressions --check --base-ref SHA --require-base SRC`
4. `oo-ratchet layers --check --base-ref SHA --require-base SRC`
5. `oo-ratchet design --base-ref SHA --enforce SRC`

Skip `layers` if `pyproject.toml` has no `[tool.oo-ratchet.layers]` table, and
say that you skipped it. A gate whose baseline does not exist yet passes as the
first-adoption bootstrap; say so rather than reporting it as checked.

Report one line per gate: pass or fail. For a failure, quote the failing rows and
the `FAIL:` lines verbatim. Exit 0 is a pass, exit 1 is a failure, and exit 2
means the input was bad (a missing source directory, an unresolvable base, an
invalid layer table): quote the message.

Change no file. Do not retry with a flag that waives a rule. If a gate fails,
say that `/oo-ratchet:improve` works the fixes, and that `/oo-ratchet:update`
refreshes the baselines once the code is right.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.

This is the dev command: it must exercise the working tree, so the
`oo-ratchet` on the PATH has to be an editable install of this checkout. If it
is not, or `oo-ratchet goal guide` reports an older CLI than the working tree,
tell the person to run `uv tool install --editable .` from the repository root
and stop.
