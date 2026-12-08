---
description: "[dev] Show how far the package is from its oo-ratchet goal"
argument-hint: "[SRC] [--all | --next N | --cause ID]"
allowed-tools: Bash(oo-ratchet goal show:*), Read, Glob, Grep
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

Run `oo-ratchet goal show SRC` from the working directory above, with `SRC` the
source directory above, followed by every other argument exactly as typed, in
order, none dropped (`--all`, `--next N`, `--cause ID`), and show its output in
full. Then say, in plain words:

- which checks are met and which are not, with the gap count and the allowance
  of each;
- the next fixes it lists, largest first.

`--all` lists every cause, `--next N` lists N fixes (the default is 3), and
`--cause ID` gives the status and advice for one cause.

Exit 0 means the table was printed. Exit 1 means a check in enforce mode is not
met: report that as the status, not as an error. Exit 2 means no answer was
possible (no goal table in `pyproject.toml`, a missing source directory, an
unparseable file): quote the message and tell the person that `/oo-ratchet-dev:setup-dev`
creates the goal tables.

Change no file. This command only reports.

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
