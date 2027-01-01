---
description: "[dev] Set a repository up for oo-ratchet: layers, baselines, goal and agent guide"
argument-hint: "[SRC]"
allowed-tools: Bash(oo-ratchet layers suggest:*), Bash(oo-ratchet oo update:*), Bash(oo-ratchet coupling update:*), Bash(oo-ratchet suppressions update:*), Bash(oo-ratchet layers update:*), Bash(oo-ratchet goal show:*), Bash(oo-ratchet enable:*), Bash(git rev-parse:*), Bash(git status:*), Read, Edit, Write, Glob, Grep
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

`SRC` is the package directory, for example `src/shop/`. If the arguments name
none and `[tool.oo-ratchet]` in `pyproject.toml` declares both `roots` and
`namespace`, leave `SRC` out of every `oo-ratchet` command below: the CLI then
scans every configured root. Naming one root as `SRC` ignores `roots`. With
`roots` and no `namespace`, a call without `SRC` is refused
(`multiple roots need --namespace or configured namespace`), so do not leave it
out. Otherwise, if they name none, find the package: look for
`src/*/__init__.py` and the `[project]` name in `pyproject.toml`. Then use the
package named like the `[project]` name in `pyproject.toml` (ignoring case, with
`-` and `.` as `_`), or the only code under `src/` when that code is a package,
and say which you chose in one line. If other code makes the choice ambiguous,
ask the person which. The person typed this command, so the files below are
written without asking first, and each decision is reported at the end.

**Working directory.** Pick it once and run every `oo-ratchet` and `git` command
below from it. With `SRC` left out because of `roots`, it is the directory of
the `pyproject.toml` that declares them. Otherwise it is the root of the
checkout that holds `SRC`, the nearest directory at or above `SRC` with a `.git`
entry, and `SRC` is written relative to it. If the shell is elsewhere, run
`cd DIRECTORY` as a command of its own, never joined to another with `&&`, so
that each later command still matches its pre-approval.

## Task

**Several packages.** A repository can hold more than one package. Look for
`pyproject.toml` files and `src/*/__init__.py` below the root (`packages/*/`
is the usual place) before step 1, and say which case applies.

- One import name in several directories, such as `src/shop` and
  `packages/shop-client/src/shop`: this is one scan. If `[tool.oo-ratchet]`
  does not yet declare `namespace` and `roots`, add them to the root
  `pyproject.toml` first (`namespace = "shop"`, `roots` listing each package
  directory itself, not the `src` above it), then run every step once with `SRC`
  left out.
- Different import names, such as `src/shop` and
  `packages/tools/src/shop_tools`: each is its own scan. Do steps 1 to 3 once
  for each package, naming its `SRC`; passing two to one command exits 2. The
  `oo`, `coupling` and `layers` baselines are shared files that keep every
  package's rows. The `suppressions` baseline holds one total, so run
  `oo-ratchet suppressions update SRC` for the main package only and leave it
  out for the others. Each package's tables go in its own `PYPROJECT`, as
  defined below. When two packages have the same `PYPROJECT`, its tables are
  shared: add the later package's modules to the same `[tool.oo-ratchet.layers]`
  table, and for each goal table already there raise `allow` to the later
  package's count when that count is larger, so that `allow` is the largest
  count any one package has. Do step 4 once.

`PYPROJECT` is the file the CLI reads the ring and goal tables from. With `SRC`
left out because of `roots`, it is the file declaring them. Otherwise it is the
nearest `pyproject.toml` in `SRC` or a directory above it, up to the root of the
checkout that holds `SRC`. A git submodule does not end that search: it goes on
into the project that contains it. In a nested project that is not the repository root's
file. If that whole search finds none, create it at the root of the checkout that
holds `SRC`, the nearest directory at or above `SRC` with a `.git` entry; inside
a submodule, that is the submodule's own root. The CLI never reads a file outside
a linked worktree, or a nested repository that is not a submodule, for a source
inside it.

If `PYPROJECT` already has a `[tool.oo-ratchet.layers]` table or any
`[tool.oo-ratchet.goal.` table, keep it: say what exists and do only the steps
still missing. One goal table does not mean the goal step is done: in step 3,
add each goal table that is missing. Leave the tables that were there before this
run unchanged, except as the several-packages rule above says for a shared
`PYPROJECT`.

1. **Layers table.** Run `oo-ratchet layers suggest SRC` and show its output.
   It writes nothing. Copy the suggested `[tool.oo-ratchet.layers]` table into
   `PYPROJECT`. A conflict stays out of the table, so keep each conflicting
   module unassigned and list it with its reason for the person to decide. A
   module under `# Unclassified:` stays unassigned, whatever its evidence says,
   even `reaches no IO`: the suggester leaves a module with no declared or named
   intent unclassified on purpose, and an IO-free module can belong to any ring.
   List each one with its reason for the person to classify. A wrong ring
   silently passes forbidden imports, so report every assignment the suggester
   made and its reason.

2. **Baselines.** Run these in this order. Each writes the first baseline for its
   gate into `.punt-labs/oo-ratchet/`:
   `oo-ratchet suppressions update SRC`, then `oo-ratchet oo update SRC`,
   then `oo-ratchet coupling update SRC`, then `oo-ratchet layers update SRC`.
   Skip the last if step 1 left modules unassigned, and say why: the layers gate
   refuses a table that does not cover the package.

3. **Goal.** Add one `[tool.oo-ratchet.goal.CHECK]` table to `PYPROJECT` for
   each of `layers`, `design`, `oo`, `coupling` and `suppressions`, each with
   `mode = "advise"` and `allow = 0`, and `[tool.oo-ratchet.goal.design-advisory]`
   with `allow = 0`. Run `oo-ratchet goal show SRC` and read the gap count of each
   check. Set `allow` only on the tables this step added, to that count, except `layers` when step 1 left
   modules unassigned: leave its `allow` at 0, because an unassigned module is a
   gap to resolve, not an allowance. Today's gaps are the starting allowances,
   and `/oo-ratchet-dev:goal-dev` tightens them from there. Run `oo-ratchet goal show SRC`
   again and confirm that every check with an added table is met. Report a table
   that was already there and is not met; do not change it. If `layers` is not met, say
   so, list the unassigned modules, and say that setup is not complete until the
   person classifies them.

4. **Agent guide.** Run `oo-ratchet enable --scope project` from the working
   directory. It writes the guide `.punt-labs/oo-ratchet/CLAUDE.md` and the
   marker `.punt-labs/oo-ratchet/enabled`, and adds the line that imports the
   guide to the `CLAUDE.md` at the root of the checkout, creating that file when
   there is none. It adds the permission rules for `oo-ratchet` to
   `.claude/settings.json`, records them in
   `.punt-labs/oo-ratchet/granted.json`, and turns the plugin on in that file. The guide tells every agent working in the repository to run
   the gates before a commit and to update the baselines after scores move.
   Running it again changes nothing. Show what it printed. Exit 1 means the files
   are written and `claude` failed: quote the error and go on. If it exits 2, quote
   the message, which lists what it had already written, say the guide is not
   fully installed, and go on to the report.

5. **Report.** Run `git status` and list what changed: `PYPROJECT`, the
   files in `.punt-labs/oo-ratchet/`, `CLAUDE.md` and `.claude/settings.json`. Tell the person to commit
   them. Then say what is still to do. Search the files under
   `.github/workflows/` for `oo-ratchet` and for a `make` target that runs it
   (`make check`, `make check-oo` and the like; read the `Makefile` to see which
   targets call `oo-ratchet`). If a workflow already runs the gates, say which
   file. A `Makefile` target that no workflow calls does not count. Otherwise say this: Nothing runs the gates in CI
   yet; the Makefile targets and the CI steps are in
   <https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md#makefile-targets>
   and
   <https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md#ci-workflow>.
   Last, say that `/oo-ratchet-dev:check-dev` runs the gates as CI does, `/oo-ratchet-dev:status-dev` shows the
   goal, and `/oo-ratchet-dev:improve-dev` works the fixes. Do not commit.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.

If an `oo-ratchet` command exits 2 with `unrecognized arguments` or
`invalid choice`, the installed CLI is older than the noun-verb commands
this plugin runs (0.11.0). Tell the person to run
`uv tool upgrade punt-oo-ratchet` and stop.

If `oo-ratchet enable` exits 2 with `No such command 'enable'`, the installed
CLI is older than the `enable` command. Tell the person to run
`uv tool upgrade punt-oo-ratchet` and then this command again; the steps before
it are done and are kept.

This is the dev command: it must exercise the working tree. Before anything
else, run `oo-ratchet doctor` (the person approves it when prompted) and read
its `install` line. It must say `editable install of` followed by the root of
the oo-ratchet checkout that supplies this plugin, which is not necessarily the
checkout that holds `SRC`. If it says `not editable`, or names another
directory, tell the person to run `uv tool install --editable .` from that
oo-ratchet checkout's root and
stop. Do not take `oo-ratchet goal guide` as proof of the install: a release
prints the same guide.
