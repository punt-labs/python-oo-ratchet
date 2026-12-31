---
description: "Turn oo-ratchet off in this repository"
argument-hint: "[--scope local|project] [--opt-out]"
allowed-tools: Bash(oo-ratchet disable:*), Read
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

## Task

Run `oo-ratchet disable` from the root of the repository, followed by the arguments.
Replace a bare word `project` or `local` with `--scope project` or `--scope local`,
and pass every other argument exactly as typed. Show the output in full. Then say which files changed. The guide and the baselines are kept.

Options: `--scope local|project`, `--opt-out` records that the project does not want it (project scope).

Exit 0 means it is done. Exit 1 means `claude` failed and files may already have
changed: show the list it printed, say which of them to commit, and quote the
error. For any other exit, quote the message, which names anything already
changed, and stop.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.
