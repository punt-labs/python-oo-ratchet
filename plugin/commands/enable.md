---
description: "Turn oo-ratchet on in this repository"
argument-hint: "[--scope local|project] [--refresh | --clear-opt-out]"
allowed-tools: Read
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

## Task

A bare word `project` or `local` among the arguments means `--scope project` or
`--scope local`.

Run `oo-ratchet enable` from the root of the repository, followed by every argument
exactly as typed, and show its output in full. Then say which files changed, and which of them to commit.

Options: `--scope local|project`, `--refresh` rewrites an older guide, `--clear-opt-out` lifts a project opt-out (project scope).

Exit 0 means it is done. Exit 1 means `claude` failed and files may already have
changed: show the list it printed, say which of them to commit, and quote the
error. For any other exit, quote the message, which names anything already
changed, and stop.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.
