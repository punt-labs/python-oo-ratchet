---
description: "[dev] Show how far the package is from its oo-ratchet goal"
argument-hint: "[SRC] [--all | --next N | --cause ID]"
allowed-tools: Bash(oo-ratchet goal show:*), Read, Glob, Grep
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

`SRC` is the package directory, for example `src/shop/`. If the arguments name
no source directory, use the one the repository already names: the roots and
namespace under `[tool.oo-ratchet]` in `pyproject.toml`, or the directory its
`Makefile` passes to `oo-ratchet`. If neither names one, ask the person.

## Task

Run `oo-ratchet goal show $ARGUMENTS` from the repository root and show its
output in full. Then say, in plain words:

- which checks are met and which are not, with the gap count and the allowance
  of each;
- the next fixes it lists, largest first.

`--all` lists every cause, `--next N` lists N fixes (the default is 3), and
`--cause ID` gives the status and advice for one cause.

Exit 0 means the table was printed. Exit 1 means a check in enforce mode is not
met: report that as the status, not as an error. Exit 2 means no answer was
possible (no goal table in `pyproject.toml`, a missing source directory, an
unparseable file): quote the message and tell the person that `/oo-ratchet:setup`
creates the goal tables.

Change no file. This command only reports.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.

This is the dev command: it must exercise the working tree, so the
`oo-ratchet` on the PATH has to be an editable install of this checkout. If it
is not, or `oo-ratchet goal guide` reports an older CLI than the working tree,
tell the person to run `uv tool install --editable .` from the repository root
and stop.
