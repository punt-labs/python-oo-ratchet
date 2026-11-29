---
description: "Improve the package toward its oo-ratchet goal, one fix per round"
argument-hint: "[--rounds N]"
allowed-tools: Bash(oo-ratchet:*), Bash(git rev-parse:*), Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git add:*), Bash(git commit:*), Bash(git restore:*), Bash(git revert:*), Bash(make:*), Bash(uv run:*), Read, Edit, Write, Glob, Grep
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

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.
