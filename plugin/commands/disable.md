---
description: "Turn oo-ratchet off in this repository"
argument-hint: "[--scope local|project] [--opt-out]"
allowed-tools: Read
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

## Task

Run `oo-ratchet disable` from the root of the repository, followed by every argument
exactly as typed, and show its output in full. Then say which files changed. The guide and the baselines are kept.

Options: `--scope local|project`, `--opt-out` records that the project does not want it (project scope).

Exit 0 means it is done. For any other exit, quote the message and stop.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.
