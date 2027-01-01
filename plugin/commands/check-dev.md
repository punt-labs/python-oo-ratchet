---
description: "[dev] Run the ratchet gates exactly as CI runs them"
argument-hint: "[SRC] [--base BRANCH]"
allowed-tools: Bash(oo-ratchet oo check:*), Bash(oo-ratchet coupling check:*), Bash(oo-ratchet suppressions check:*), Bash(oo-ratchet layers check:*), Bash(oo-ratchet design check:*), Bash(oo-ratchet goal show:*), Bash(git merge-base:*), Bash(git rev-parse:*), Read, Glob
---
<!-- markdownlint-disable MD041 -->

## Input

Arguments: $ARGUMENTS

`SRC` is the package directory, for example `src/shop/`. If the arguments name
no source directory and `[tool.oo-ratchet]` in `pyproject.toml` declares both
`roots` and `namespace`, leave `SRC` out of every `oo-ratchet` command below:
the CLI then scans every configured root. Naming one root as `SRC` ignores
`roots`. With `roots` and no `namespace`, a call without `SRC` is refused
(`multiple roots need --namespace or configured namespace`), so do not leave it
out. Otherwise, if they name none, use the directory its `Makefile` passes to
`oo-ratchet`. If neither names one, look for `src/*/__init__.py`: use the
package named like the `[project]` name in `pyproject.toml` (ignoring case, with
`-` and `.` as `_`), or the only code under `src/` when that code is a package,
and say which you chose in one line. If none is found, stop with one line: no
package was found, and `SRC` names one, for example `src/shop/`.

**Working directory.** Pick it once and run every `oo-ratchet` and `git` command
below from it. With `SRC` left out because of `roots`, it is the directory of
the `pyproject.toml` that declares them. Otherwise it is the root of the
checkout that holds `SRC`, the nearest directory at or above `SRC` with a `.git`
entry, and `SRC` is written relative to it. If the shell is elsewhere, run
`cd DIRECTORY` as a command of its own, never joined to another with `&&`, so
that each later command still matches its pre-approval.

## Task

`BASE` is `main` unless the person names another branch with `--base BRANCH`,
for work that will merge into that branch: CI compares with the branch the
work targets. Say in one line which you used.

CI compares your branch with the commit where it left `BASE`, not with the tip
of `BASE`, so find that commit first. Run `git merge-base origin/BASE HEAD` and
keep the SHA it prints. If it fails because `origin/BASE` is missing, run
`git fetch origin +refs/heads/BASE:refs/remotes/origin/BASE` (the person
approves it when prompted) and try once
more; if it still fails, quote the message and stop. In a
shallow clone, where `git rev-parse --is-shallow-repository` prints `true`, the
merge base can be missing even when `origin/BASE` is there: run
`git fetch --unshallow origin +refs/heads/BASE:refs/remotes/origin/BASE` and
try once more.

Find the branch with `git rev-parse --abbrev-ref HEAD`. On a `release/*` or
`post-release/*` branch CI passes `--allow-no-improvement` to the OO gate, so a
release branch need not improve a metric. On such a branch, add
`--allow-no-improvement` to the `oo` gate and nowhere else; on any other branch
run it without the flag. If it prints `HEAD`, the checkout is detached and the
branch name is unknown: run the `oo` gate without the flag, the stricter
reading, and say in one line that a release branch must be checked out by
name to get the waiver.

Run each gate from the working directory above, in this order, with that SHA in
place of `SHA`:

1. `oo-ratchet oo check --base-ref SHA --require-base SRC`
2. `oo-ratchet coupling check --base-ref SHA --require-base SRC`
3. `oo-ratchet suppressions check --base-ref SHA --require-base SRC`
4. `oo-ratchet layers check --base-ref SHA --require-base SRC`
5. `oo-ratchet design check --base-ref SHA SRC`

Run all five, whatever the repository configures. Call `layers` a CI check only
if the repository's CI workflow runs it. With no ring table for `SRC`, `layers`
exits 1 with `FAIL: no [tool.oo-ratchet.layers] table above SRC`: report that as
a failure, and say that `/oo-ratchet-dev:setup-dev` writes the
table.

After the gates, whatever they reported, check the goal as well. Run
`oo-ratchet goal show --base-ref SHA SRC` and report it on a line of its own,
apart from the gates. Exit 0 means the goal is met or only `advise` targets are
over. Exit 1 means an `enforce` target is over its allowance: report a failed
check, not an error, and quote the `Where you are` paragraph. Exit 2 means no
answer: quote the message. With no goal table it exits 2, and
`/oo-ratchet-dev:setup-dev` writes the tables. Quote any warning that the goal loosened
since `SHA`; a warning changes no exit status. Call `goal` a CI check only if the
repository's CI workflow runs it.

A gate compared nothing only when its output says `first-adoption bootstrap pass`:
report it as not checked, not as a pass. A baseline missing at `SHA` does not by
itself excuse a gate (the CLI looks at `origin/main` here whatever `BASE` is):

- `oo` and `coupling` bootstrap only when neither `SHA` nor the tip of
  `origin/main` has their baseline, even if the branch commits one. When only
  the tip has it they exit 1 with
  `base commit predates baseline adoption; rebase onto current main`.
- `suppressions` counts the source at `SHA`, baseline or not. It bootstraps only
  when `SRC` exists at neither commit, and exits 1 when only the tip has it.
- `layers` still judges the tree against its table and the branch's baseline
  when neither `SHA` nor the tip has a baseline. When only the tip has one it
  exits 1 with the same message as `oo`.
- `design` has no baseline.

Report one line per gate: pass or fail. For a failure, quote the failing rows and
the `FAIL:` lines verbatim. Exit 0 is a pass, exit 1 is a failure, and exit 2
means the input was bad: quote the message. `layers` exits 1 for an invalid layer
table, and `design` exits 2 for one.

A repository that still has state files in its root gets them moved into
`.punt-labs/oo-ratchet/` by the first gate run. That is the one change these
commands make: report the move and tell the person to commit it.

Change no file yourself. Apart from `--allow-no-improvement` above, do not retry with a flag that waives a
rule. If a gate or the goal check fails,
say that `/oo-ratchet-dev:improve-dev` works the fixes, and that `/oo-ratchet-dev:update-dev`
refreshes the baselines once the code is right.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.

If an `oo-ratchet` command exits 2 with `unrecognized arguments` or
`invalid choice`, the installed CLI is older than the noun-verb commands
this plugin runs (0.11.0). Tell the person to run
`uv tool upgrade punt-oo-ratchet` and stop.

This is the dev command: it must exercise the working tree. Before anything
else, run `oo-ratchet doctor` (the person approves it when prompted) and read
its `install` line. It must say `editable install of` followed by the root of
the oo-ratchet checkout that supplies this plugin, which is not necessarily the
checkout that holds `SRC`. If it says `not editable`, or names another
directory, tell the person to run `uv tool install --editable .` from that
oo-ratchet checkout's root and
stop. Do not take `oo-ratchet goal guide` as proof of the install: a release
prints the same guide.
