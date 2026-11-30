---
description: "[dev] Set a repository up for oo-ratchet: layers, baselines and goal"
argument-hint: "[SRC]"
allowed-tools: Bash(oo-ratchet layers --suggest:*), Bash(oo-ratchet oo --update:*), Bash(oo-ratchet coupling --update:*), Bash(oo-ratchet suppressions --update:*), Bash(oo-ratchet layers --update:*), Bash(oo-ratchet goal show:*), Bash(git rev-parse:*), Bash(git status:*), Read, Edit, Write, Glob, Grep
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

`SRC` is the package directory, for example `src/shop/`. If the arguments name
none, find the package: look for `src/*/__init__.py` and the `[project]` name in
`pyproject.toml`. If exactly one candidate exists use it; if several do, ask the
person which. The person typed this command, so the files below are written
without asking first, and each decision is reported at the end.

## Task

Work from the repository root. If `pyproject.toml` already has a
`[tool.oo-ratchet.layers]` table or any `[tool.oo-ratchet.goal.` table, keep it:
say what exists and do only the steps still missing.

1. **Layers table.** Run `oo-ratchet layers --suggest SRC` and show its output.
   It writes nothing. Copy the suggested `[tool.oo-ratchet.layers]` table into
   `pyproject.toml`. A conflict stays out of the table, so keep each conflicting
   module unassigned and list it with its reason for the person to decide. Any
   unclassified module, including one that reaches no IO, is listed with its
   reason and evidence, not assigned: the person decides its ring. Copy only
   assignments the suggester actually makes. A wrong ring silently passes
   forbidden imports, so report every assignment and its reason.

2. **Baselines.** Run these in this order. Each writes the first baseline for its
   gate into `.punt-labs/oo-ratchet/`:
   `oo-ratchet suppressions --update SRC`, then `oo-ratchet oo --update SRC`,
   then `oo-ratchet coupling --update SRC`, then `oo-ratchet layers --update SRC`.
   Skip the last if step 1 left modules unassigned, and say why: the layers gate
   refuses a table that does not cover the package.

3. **Goal.** Add one `[tool.oo-ratchet.goal.CHECK]` table to `pyproject.toml` for
   each of `layers`, `design`, `oo`, `coupling` and `suppressions`, each with
   `mode = "advise"` and `allow = 0`, and `[tool.oo-ratchet.goal.design-advisory]`
   with `allow = 0`. Run `oo-ratchet goal show SRC` and read the gap count of each
   check. Set each `allow` to that count: today's gaps are the starting
   allowances, and `/oo-ratchet:goal` tightens them from there. Run
   `oo-ratchet goal show SRC` again. If any modules remain unassigned, do not
   claim that every check is met or that setup is complete: report the unresolved
   modules and the layers check as failed or skipped, and defer declaring the
   layers target complete until the person resolves the assignments. Otherwise
   confirm that every check is met.

4. **Report.** Run `git status` and list what changed: `pyproject.toml` and the
   files in `.punt-labs/oo-ratchet/`. Tell the person to commit them, and that
   `/oo-ratchet:check` runs the gates as CI does, `/oo-ratchet:status` shows the
   goal, and `/oo-ratchet:improve` works the fixes. Do not commit.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.

This is the dev command: it must exercise the working tree, so the
`oo-ratchet` on the PATH has to be an editable install of this checkout. If it
is not, or `oo-ratchet goal guide` reports an older CLI than the working tree,
tell the person to run `uv tool install --editable .` from the repository root
and stop.
