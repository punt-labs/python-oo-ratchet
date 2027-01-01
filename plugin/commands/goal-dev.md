---
description: "[dev] Show the goal targets, or tighten one in pyproject.toml"
argument-hint: "[SRC] [CHECK allow N | CHECK mode enforce]"
allowed-tools: Bash(oo-ratchet goal show:*), Bash(git rev-parse:*), Bash(git diff:*), Read, Edit, Glob, Grep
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

`PYPROJECT` is the file the CLI reads the ring and goal tables from. With `SRC`
left out because of `roots`, it is the file declaring them. Otherwise it is the
nearest `pyproject.toml` in `SRC` or a directory above it, up to the root of the
checkout that holds `SRC`. A git submodule does not end that search: it goes on
into the project that contains it. In a nested project that is not the repository root's
file.

The goal is one table per check in `PYPROJECT`:
`[tool.oo-ratchet.goal.CHECK]` with a `mode` (`advise` or `enforce`) and an
`allow` count, where `CHECK` is `layers`, `design`, `design-advisory`, `oo`,
`coupling` or `suppressions`. `[tool.oo-ratchet.goal.design-advisory]` never
enforces, so `design-advisory` takes no `mode enforce`: refuse it and say why.
It may also hold a `reviewed` list: the findings left on purpose, each with a
reason, which the check does not count.
A check is met when its gaps are at or under `allow`.

## Task

With no `CHECK` arguments, read those tables from `PYPROJECT`, run
`oo-ratchet goal show SRC`, and report each check: its mode, its allowance, its
current gap count and whether it is met.

With `CHECK allow N`, `N` is a whole number, 0 or more; refuse anything else
before editing, because the CLI rejects the file. Set that table's `allow` to N. With `CHECK mode enforce`,
set its `mode` to `enforce`. Edit only that one table in `PYPROJECT` and
nothing else.

Never raise an allowance and never change `enforce` back to `advise`: a goal only
tightens. If the person asks for a higher `allow` than the current one, refuse and
say why. If N is higher than the check's current gap count, say that the check
would be met with room to spare and offer to set `allow` to the gap count instead.

After an edit, run `oo-ratchet goal show --base-ref HEAD SRC`. It warns if the
goal loosened since `HEAD`; there must be no such warning. Then run
`git diff PYPROJECT` and show the person the change. Do not commit it.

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
