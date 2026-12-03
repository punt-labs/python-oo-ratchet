---
description: "[dev] Refresh the ratchet baselines after a change; only tightens"
argument-hint: "[SRC]"
allowed-tools: Bash(oo-ratchet oo --update:*), Bash(oo-ratchet coupling --update:*), Bash(oo-ratchet suppressions --update:*), Bash(oo-ratchet layers --update:*), Bash(git merge-base:*), Bash(git rev-parse:*), Bash(git status:*), Bash(git diff:*), Read
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

`SRC` is the package directory, for example `src/shop/`. If the arguments name
no source directory, use the one the repository already names: the roots and
namespace under `[tool.oo-ratchet]` in `pyproject.toml`, or the directory its
`Makefile` passes to `oo-ratchet`. If neither names one, ask the person.

## Task

An update rewrites the recorded scores of the files the change touched, so the
next check compares against the new code. It never loosens a recorded score: a
gate that sees a regression refuses, and the code is what has to change.

Find the commit where the branch left its base branch: `main` unless the pull
request targets another branch (if you do not know the target, ask the person).
For `main`, run `git merge-base origin/main HEAD`; for another branch `B`, run
`git merge-base origin/B HEAD`. Keep the SHA it prints. If that fails because the
remote branch is missing, tell the person to fetch that branch (for `main`,
`git fetch origin main`) and stop.

Run these from the repository root, in this order, with that SHA in place of
`SHA`:

1. `oo-ratchet suppressions --update SRC`
2. `oo-ratchet oo --update --base-ref SHA SRC`
3. `oo-ratchet coupling --update --base-ref SHA SRC`
4. `oo-ratchet layers --update SRC`

Skip `layers` if `pyproject.toml` has no `[tool.oo-ratchet.layers]` table, and say
that you skipped it. Report one line per gate: what it wrote, or its refusal
quoted verbatim. If a gate refuses, stop there, say which file and metric got
worse, and say that `/oo-ratchet-dev:improve-dev` works the fixes. Do not look for a way
around the refusal.

When all four finish, run `git status` and list the files that changed in
`.punt-labs/oo-ratchet/`. Tell the person to commit them with the source change,
because CI requires the committed baseline to equal the current scores. Do not
commit them.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.

This is the dev command: it must exercise the working tree. Before anything
else, run `oo-ratchet doctor` (the person approves it when prompted) and read
its `install` line. It must say `editable install of` followed by this
repository's root. If it says `not editable`, or names another directory, tell
the person to run `uv tool install --editable .` from the repository root and
stop. Do not take `oo-ratchet goal guide` as proof of the install: a release
prints the same guide.
