---
description: "[dev] Refresh the ratchet baselines after a change; only tightens"
argument-hint: "[SRC] [--base BRANCH]"
allowed-tools: Bash(oo-ratchet oo update:*), Bash(oo-ratchet coupling update:*), Bash(oo-ratchet suppressions update:*), Bash(oo-ratchet layers update:*), Bash(git merge-base:*), Bash(git rev-parse:*), Bash(git status:*), Bash(git diff:*), Read
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

`SRC` is the package directory, for example `src/shop/`. If the arguments name
no source directory and `[tool.oo-ratchet]` in `pyproject.toml` declares both
`roots` and `namespace`, leave `SRC` out of every `oo-ratchet` command below:
the CLI then scans every configured root. Naming one root as `SRC` ignores
`roots`. With `roots` and no `namespace`, a call without `SRC` is refused
(`multiple roots need --namespace or configured namespace`), so do not leave it
out. Otherwise, if they name none, use the directory its `Makefile` passes to
`oo-ratchet`. If neither names one, look for `src/*/__init__.py`: use the
package named like the `[project]` name in `pyproject.toml` (ignoring case, with
`-` and `.` as `_`), or the only code under `src/` when that code is a package,
and say which you chose in one line. If none is found, stop with one line: no
package was found, and `SRC` names one, for example `src/shop/`.

**Working directory.** Pick it once and run every `oo-ratchet` and `git` command
below from it. With `SRC` left out because of `roots`, it is the directory of
the `pyproject.toml` that declares them. Otherwise it is the root of the
checkout that holds `SRC`, the nearest directory at or above `SRC` with a `.git`
entry, and `SRC` is written relative to it. If the shell is elsewhere, run
`cd DIRECTORY` as a command of its own, never joined to another with `&&`, so
that each later command still matches its pre-approval.

## Task

An update rewrites the recorded scores of the files the change touched, so the
next check compares against the new code. It never records more than `check`
accepts against the same base: a gate that sees a regression refuses, and the
code is what has to change. For `suppressions`, the recorded total can rise, up
to what `check` accepts, when the total in the baseline file is stale.

`BASE` is `main` unless the person names another branch with `--base BRANCH`,
for work that will merge into that branch: CI compares with the branch the
work targets. Say in one line which you used.

Find the commit where the branch left `BASE`. Run `git merge-base origin/BASE HEAD`
and keep the SHA it prints. If that fails because `origin/BASE` is missing, run
`git fetch origin +refs/heads/BASE:refs/remotes/origin/BASE` (the person
approves it when prompted) and try once
more; if it still fails, quote the message and stop. In a
shallow clone, where `git rev-parse --is-shallow-repository` prints `true`, the
merge base can be missing even when `origin/BASE` is there: run
`git fetch --unshallow origin +refs/heads/BASE:refs/remotes/origin/BASE` and
try once more.

`PYPROJECT` is the file the CLI reads the ring and goal tables from. With `SRC`
left out because of `roots`, it is the file declaring them. Otherwise it is the
nearest `pyproject.toml` in `SRC` or a directory above it, up to the root of the
checkout that holds `SRC`. A git submodule does not end that search: it goes on
into the project that contains it. In a nested project that is not the repository root's
file.

Run these from the working directory above, in this order, with that SHA in
place of `SHA`:

1. `oo-ratchet suppressions update --base-ref SHA SRC`
2. `oo-ratchet oo update --base-ref SHA SRC`
3. `oo-ratchet coupling update --base-ref SHA SRC`
4. `oo-ratchet layers update SRC`

Skip `layers` if `PYPROJECT` has no `[tool.oo-ratchet.layers]` table, and say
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

If an `oo-ratchet` command exits 2 with `unrecognized arguments` or
`invalid choice`, the installed CLI is older than the noun-verb commands
this plugin runs (0.11.0). Tell the person to run
`uv tool upgrade punt-oo-ratchet` and stop.

This is the dev command: it must exercise the working tree. Before anything
else, run `oo-ratchet doctor` (the person approves it when prompted) and read
its `install` line. It must say `editable install of` followed by the root of
the oo-ratchet checkout that supplies this plugin, which is not necessarily the
checkout that holds `SRC`. If it says `not editable`, or names another
directory, tell the person to run `uv tool install --editable .` from that
oo-ratchet checkout's root and
stop. Do not take `oo-ratchet goal guide` as proof of the install: a release
prints the same guide.
