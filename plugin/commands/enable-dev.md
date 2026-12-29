---
description: "[dev] Turn oo-ratchet on in this repository"
argument-hint: "[--scope local|project] [--refresh | --clear-opt-out]"
allowed-tools: Read
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

## Task

Run `oo-ratchet enable` from the root of the repository, followed by every argument
exactly as typed, and show its output in full. Then say which files changed, and which of them to commit.

Options: `--scope local|project`, `--refresh` rewrites an older guide, `--clear-opt-out` lifts a project opt-out (project scope).

Exit 0 means it is done. For any other exit, quote the message and stop.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.

This is the dev command: it must exercise the working tree. Before anything
else, run `oo-ratchet doctor` (the person approves it when prompted) and read
its `install` line. It must say `editable install of` followed by the root of
the oo-ratchet checkout that supplies this plugin, which is not necessarily the
checkout that holds `SRC`. If it says `not editable`, or names another
directory, tell the person to run `uv tool install --editable .` from that
oo-ratchet checkout's root and
stop. Do not take `oo-ratchet goal guide` as proof of the install: a release
prints the same guide.
