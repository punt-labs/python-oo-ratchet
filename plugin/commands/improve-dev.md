---
description: "[dev] Improve the package toward its oo-ratchet goal, one fix per round"
argument-hint: "[SRC] [--rounds N]"
allowed-tools: Bash(oo-ratchet goal:*), Bash(oo-ratchet oo update:*), Bash(oo-ratchet coupling update:*), Bash(oo-ratchet suppressions update:*), Bash(oo-ratchet layers update:*), Bash(git rev-parse:*), Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git add:*), Bash(git commit:*), Bash(git restore --:*), Bash(make check), Bash(make lint), Bash(make test), Bash(make type), Read, Edit, Write, Glob, Grep
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

`--rounds N` caps how many causes get worked. One round fixes one cause and
ends in one commit. If `--rounds` is missing, is not a whole number, or is less
than 1, use 1 and say so in one line. Do not ask the person for a number.

`SRC` is the package directory, for example `src/shop/`; it replaces
`SOURCE_DIR` everywhere in the guide. When `SRC` is left out, drop `SOURCE_DIR`
from the guide's commands. If the arguments name no source directory and
`[tool.oo-ratchet]` in `pyproject.toml` declares both `roots` and `namespace`,
leave `SRC` out of every `oo-ratchet` command below: the CLI then scans every
configured root. Naming one root as `SRC` ignores `roots`. With `roots` and no
`namespace`, a call without `SRC` is refused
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

Run `oo-ratchet goal guide` and read its output in full. It is the
instructions for this session, written by the installed version of the tool.
Follow it exactly, with N set to the number of rounds above. Its clean-tree rule
comes first: if `git status --porcelain --untracked-files=no` prints anything,
stop without changing any file.

If `oo-ratchet goal guide` fails because `goal` is not a known command, the
installed CLI is older than this plugin needs. Tell the person to run
`uv tool upgrade punt-oo-ratchet` and stop.

The command pre-approves only the exact commands `make check`, `make lint`,
`make test` and `make type` as the repository's own checks. If the repository
runs its checks another way, the person approves that command when prompted.

Stage only the files the kept round changed, the baseline and audit files its
updates rewrote among them, by explicit path: `git add PATH` for each one. To discard a round's uncommitted edits to a file, run
`git restore -- PATH`. To discard a file the round created, delete it with
`rm PATH`; the person approves that when prompted, since it is not
pre-approved.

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
