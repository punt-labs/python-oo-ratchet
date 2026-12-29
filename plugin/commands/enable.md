---
description: "Turn oo-ratchet on in this repository"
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
