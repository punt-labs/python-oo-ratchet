---
description: "[dev] Ask the advisor what to do next about the goal; changes nothing"
argument-hint: "[SRC] [--cause ID] [--dry-run-prompt] [--shortlist]"
allowed-tools: Bash(oo-ratchet goal propose:*), Bash(git rev-parse:*), Read, Glob, Grep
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

Run `oo-ratchet goal propose SRC` from the working directory above, with `SRC`
the source directory above, followed by every other argument exactly as typed,
in order, none dropped (`--cause ID`, `--dry-run-prompt`, `--shortlist`).
`--dry-run-prompt` must reach the command: without it the real request is sent.
The same holds for `--shortlist`. The person typed
this command, so do not ask first: the verb is the consent to send the findings,
and then the source of the modules involved, to the configured model. The key
variable (`OPENAI_API_KEY` unless `api-key-env` says otherwise in
`[tool.oo-ratchet.goal.llm]`) is the other half; the command does not set it.

With no `--cause`, the advisor chooses the next step, or at most three, from the
large structure down to the details, and plans them. With `--cause ID` it plans
that one cause. `--dry-run-prompt` prints the requests it can build before any
reply and sends nothing; use it when the person wants to see what would be sent.

With no `--cause`, a further request asks about three code smells that need a
reader (Mysterious Name, Comments, Alternative Classes with Different
Interfaces), only for the places a scan shortlisted. `--shortlist` lists those
places, needs no key and sends nothing.

Show the plan exactly as printed: the numbered steps with their file, change and
reason, and the summary. The summary ends with "Predicted impact on the score:".
Say plainly that this is the model's guess, not a measurement, and that nothing
has checked it.

Show the "Code smells" lines as printed too: the smell, the symbol, the reason
and the change for each. They are the model's judgement, nothing has checked
them, and they change no check's result.

Exit 2 means the command could not produce a plan. Before any network use it is a
refusal: the key variable is not set, the advisor is switched off by
`enabled = false`, or a setting is invalid. Quote the message, and name the
setting only when the message names one. Exit 2 can also follow a failed model
request, after source was sent; do not say nothing was sent unless the message
says so. Quote the message in that case. Exit 1 means no usable plan came back:
quote the message and say that running the command again asks again. A plan can
be printed with exit 1 when only the smell review got no answer.

Change no file. The advisor only plans. `/oo-ratchet-dev:improve-dev` is the command that
makes changes.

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
