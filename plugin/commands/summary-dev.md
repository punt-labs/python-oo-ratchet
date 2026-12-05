---
description: "[dev] Summarize what changed against the goal since a commit"
argument-hint: "[SRC] [--since SHA]"
allowed-tools: Bash(oo-ratchet goal summary:*), Bash(git merge-base:*), Bash(git rev-parse:*), Bash(git log:*), Read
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

`--since SHA` names the commit to measure from. If the person gives none, omit
`--since` entirely: `goal summary` picks a start that lies on the first-parent
path to `HEAD`, which `git merge-base origin/main HEAD` need not be once the
branch has merged a newer `main`. Use an explicitly given SHA as written.

## Task

Run `oo-ratchet goal summary SRC --since SHA` from the working directory above
(leave out `--since SHA` when no SHA was given) and show its table in full. It
measures the start commit and each later commit on the first-parent path to
`HEAD`. Then say, in plain words, which checks moved, in
which direction, and by how many gaps, since that commit.

Only committed work is measured: uncommitted edits, including edits to the goal
tables, do not appear. If the person has uncommitted changes they care about,
say so.

Exit 0 means the table was printed. Exit 1 means a check in enforce mode is not
met at the last commit: report that as the status. Exit 2 means no answer was
possible (a SHA that is not a commit or not on the first-parent path to `HEAD`,
no goal table, a source directory missing at some commit): quote the message.

Change no file. `--json` prints the same measurements as one JSON object if the
person asks for it.

If `oo-ratchet` is not on the PATH, tell the person to install it with
`uv tool install punt-oo-ratchet` and stop.

This is the dev command: it must exercise the working tree. Before anything
else, run `oo-ratchet doctor` (the person approves it when prompted) and read
its `install` line. It must say `editable install of` followed by this
repository's root. If it says `not editable`, or names another directory, tell
the person to run `uv tool install --editable .` from the repository root and
stop. Do not take `oo-ratchet goal guide` as proof of the install: a release
prints the same guide.
