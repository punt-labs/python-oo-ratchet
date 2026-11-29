---
description: "Improve the package toward its oo-ratchet goal, one fix per round"
argument-hint: "[--rounds N]"
allowed-tools: Bash(oo-ratchet:*), Bash(git rev-parse:*), Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git add:*), Bash(git commit:*), Bash(git restore --:*), Bash(make check:*), Bash(make lint:*), Bash(make test:*), Bash(make type:*), Read, Edit, Write, Glob, Grep
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

`--rounds N` caps how many causes get worked. One round fixes one cause and
ends in one commit. If the arguments do not give `--rounds N`, ask the person
how many rounds to work before doing anything else.

## Task

Run `oo-ratchet goal guide` and read its output in full. It is the
instructions for this session, written by the installed version of the tool.
Follow it exactly, with N set to the number of rounds above.

The command pre-approves only `make check`, `make lint`, `make test` and
`make type` as the repository's own checks. If the repository runs its checks
another way, the person approves that command when prompted.

To discard a round's uncommitted edits, run `git restore -- PATH` for each
edited file. The command pre-approves only that form.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.
