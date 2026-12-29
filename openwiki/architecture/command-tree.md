---
type: architecture
title: The noun-verb command tree
description: How `oo-ratchet <noun> <verb>` is assembled from Typer groups, how the global --json/-v/-q flags merge, what stdout holds under --json, and which exit code each outcome gets.
tags: [cli, typer, exit-codes, json-output, telemetry]
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T21:56:10.703Z
sources:
  - id: openwiki-source-df48573e9435d2373cb62c49
    resource: repo://src/oo_ratchet/__main__.py
  - id: openwiki-source-dd75b770c7ea143216b64d94
    resource: repo://src/oo_ratchet/cli_options.py
  - id: openwiki-source-271308f6d7956b7a14f45b3e
    resource: repo://src/oo_ratchet/cli_run.py
  - id: openwiki-source-fa036f0db296c978c472e073
    resource: repo://src/oo_ratchet/cli_verbs.py
  - id: openwiki-source-65d43ffdd4e676acd85f3b76
    resource: repo://src/oo_ratchet/commands.py
  - id: openwiki-source-1d4ae46cb9187d3963c05ee1
    resource: repo://src/oo_ratchet/design/cli.py
  - id: openwiki-source-dbb79dd4dabdaa01d8c9423b
    resource: repo://src/oo_ratchet/goal/cli.py
  - id: openwiki-source-c9cb745f1769620b74e13af2
    resource: repo://src/oo_ratchet/usage.py
  - id: openwiki-source-b983fd7cceac29398b8264da
    resource: repo://tests/test_cli_contract.py
  - id: openwiki-source-a1bc0173b92087b4499ba20e
    resource: repo://tests/test_cli_verbs.py
generated: { by: "claude-code", at: "2026-12-28T21:56:10.703Z" }
---

# The noun-verb command tree

Every command is `oo-ratchet <noun> <verb> [SRC ...] [options]`. The nouns are
the six gates in `GATES` (`oo`, `coupling`, `suppressions`, `design`, `layers`,
`goal`) plus the tool commands `status`, `install`, `uninstall`, `doctor` and
`version`. `src/oo_ratchet/__main__.py` builds the tree; `main(argv)` runs it
and returns the exit code.

`main` raises Python's recursion limit to at least 20,000 for the run and
restores it afterwards: Python walks a long expression such as `a + b + c`
one call deeper per term, and the gates walk syntax trees. A module too
deep even for that is handled as a syntax error; see
[source selection](source-selection.md).

| Noun | Verbs |
| --- | --- |
| `oo` | `show`, `check`, `update`, `reconcile`, `audit`, `rebaseline`, `relax`, `log` |
| `coupling`, `suppressions` | `show`, `check`, `update`, `rebaseline`, `relax`, `log` |
| `layers` | `show`, `check`, `update`, `suggest` |
| `design` | `list`, `diff`, `check` |
| `goal` | `show`, `summary`, `propose` (with `--cause`, `--dry-run-prompt`, `--shortlist`), `guide` (see [goal mode](../goal/goal-mode.md)) |
| `status`, `install`, `uninstall`, `doctor`, `version` | none: each is a single command ([tool commands](../operations/status-install-doctor.md)) |

## How the tree is built

- **`Noun`** (`cli_verbs.py`) turns a name, help text and a tuple of `Verb`s
  into one Typer group. Its callback refuses the noun when no verb follows:
  `oo-ratchet oo` raises a usage error `oo needs a command: show, check, ...`
  and exits 2. A gate named without its verb never runs, so a script whose
  verb went missing fails instead of reading as a pass.
- **`Verb`** holds a name, help, the options it reads and a `Runner`. Its
  Typer signature is always the context, then `SRC ...` and `--namespace`
  (unless `sourced=False`, as for `goal guide`), then its own options, then
  the output flags `--json`, `-v`, `-q`.
- **`GateVerbs`** makes the verbs of one gate. Each verb's name selects the
  `GateOptions` field it sets to true (`check`, `update`, `rebaseline` ...);
  `show` and `relax` set none and `audit` sets `audit_completeness`.
  `GateVerb` refuses, when the verb is built, an action that names no
  `GateOptions` field. `show` is the one *native* verb: under `--json` it
  prints the gate's own JSON view instead of the report wrapper.
- **`rebaseline`** goes through `GateVerb._narrow`: with `--file` it resets
  only those files; without, the whole tree. Either needs a non-blank
  `--reason`, refused as an input error (exit 2) otherwise.
- **Options** are `inspect.Parameter`s in `cli_options.Opt` (`BASE_REF`,
  `REQUIRE_BASE`, `TRIPWIRE`, `REASON`, `FILES` ...). The text of `--reason`,
  `--justify` and `--source` may not look like a flag (`--anything`, `-v`,
  `-hv`): an unquoted empty `$REASON` would otherwise swallow the next flag
  into the audit entry.
- The verbs of `oo`, `coupling`, `suppressions`, `layers` and goal's `show`,
  `summary` and `propose` end in `GateCommand.main` (`gate_command.py`), the
  run those gates share; the `design` verbs run `DesignOutput` instead and
  `goal guide` prints the packaged guide itself. `GateCommand.main` does: refuse a missing source or a path outside the repository
  (exit 2), choose the mode, run the gate, print its report. A gate whose
  state is unreadable has no verdict and exits 1. See the
  [architecture overview](overview.md) and [source selection](source-selection.md).

## Global flags

`--json`, `-v/--verbose` and `-q/--quiet` are accepted before the noun or
after the verb. The root callback stores them on the context as `Settings`;
each verb's own values are merged in with `Settings.merged`, so either
placement gives the same result. `-v` and `-q` together are a usage error.
A global flag between the noun and the verb is refused with a hint saying
where it goes. `-v` echoes the diagnostic log to stderr from INFO, the
default from WARNING, `-q` only errors.

## Output and exit codes

`Output` (`cli_run.py`) writes one command's result:

- Text mode: the report lines on stdout.
- `--json`: exactly one JSON value on stdout for every run. Help and the root
  completion options are the exceptions: `-h` prints text and
  `--install-completion` / `--show-completion` print a shell script, even
  with `--json`. A native view prints as its
  own document; any other report becomes
  `{"command": "oo check", "exit": N, "report": [...]}`; a run that reached
  no verdict, a refused input or a usage error prints `{"error": "..."}`.
- Refused input writes `oo-ratchet <noun> <verb>: error: <message>` on
  stderr. A usage error writes `oo-ratchet: error: <message>` and a pointer to
  `-h`.

| Exit | Meaning |
| --- | --- |
| 0 | passed, or help was printed (a bare `oo-ratchet` prints help and exits 0) |
| 1 | a check failed, or the gate had no verdict (`NoVerdictError`: unreadable state) |
| 2 | usage or input error: bad option, missing source, path outside the repository, incomplete scan, crash |
| 130 | interrupted (Ctrl-C) |

An unexpected exception inside a verb is caught by `Invocation._recorded`:
the traceback goes to the log file, stderr gets one line
`failed unexpectedly: <Type>: <message>`, and the run exits 2. An
`IncompleteScanError` (the gate could not read all its input) is also exit 2,
never a pass and never a plain FAIL. A `typer.BadParameter` a verb
raises once it runs (a bad source selection, a blank reason) is an input
error, exit 2, with the verb's own message and no `failed unexpectedly`.

## Invocation: log and usage event

`Invocation.run` opens the diagnostic log (`~/.punt-labs/oo-ratchet/logs/oo-ratchet.log`,
via `punt-observe`) at the level `Settings` chose, then records one usage
event through `Usage` (`usage.py`). Every command in `COMMANDS` (the gates
plus `status`, `install`, `uninstall`, `doctor`) emits one
`oo-ratchet.cli.<noun>` event carrying only an outcome (`pass` for 0, `fail`
for 1, `invalid` for 2, `error` otherwise) and its duration. A crash inside
a verb is recorded as `error` (`Usage.run` classifies the exception) even
though `Invocation` then turns it into exit 2. Help and usage
errors never reach a verb, so `Invocation.answered` records the event of the
command the first non-flag word names. Capture is local and stops under
`PUNT_TELEMETRY=off` or `OO_RATCHET_TELEMETRY=off`.

## version

`oo-ratchet version` prints `oo-ratchet <version>`; with `--json`,
`{"name": "oo-ratchet", "version": "<version>"}`. There is no `--version`
flag.

## Tests

- `tests/test_cli_contract.py`: help at every path exits 0, bare noun is a
  usage error, `--json` placement, `-v`/`-q` conflict, one JSON value per run,
  crash and interrupt exit codes.
- `tests/test_cli_verbs.py`: `GateVerb` refuses an unknown action field.
