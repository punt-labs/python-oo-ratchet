# Reference

The detailed specification of every gate: commands and options, targets,
counting rules, updates and exceptions, file formats, namespace workspaces,
incomplete scans, diagnostics, and
what the gates do not measure. For setup, see
[Configuring a Repo](CONFIGURING.md). The `layers` gate is in
[LAYERS.md](LAYERS.md) and the `design` check in [DESIGN.md](DESIGN.md).

**Contents:**

- [Commands and Options](#commands-and-options)
- [Targets and Counting Rules](#targets-and-counting-rules)
- [Updating and Making Exceptions](#updating-and-making-exceptions)
- [Baseline and Audit Formats](#baseline-and-audit-formats)
- [Namespace Workspaces](#namespace-workspaces)
- [Incomplete Scans](#incomplete-scans)
- [Diagnostics and Usage Telemetry](#diagnostics-and-usage-telemetry)
- [What the Ratchet Measures and Does Not](#what-the-ratchet-measures-and-does-not)
- [Provenance](#provenance)

## Commands and Options

Every command is a noun and a verb: `oo-ratchet <noun> <verb> [SRC...]
[OPTIONS]`. The nouns are the gates `oo`, `coupling`, `suppressions`,
`layers`, `design` and `goal`. These commands take no verb:

- `status [SRC...] [--namespace NS]` reads, and never writes, each gate's state
  (like every command it writes the diagnostic log and, when enabled, a usage
  event)
  under `.punt-labs/oo-ratchet/` of the root that gate uses: for `oo`,
  `coupling` and `suppressions` the repository holding the working directory
  (the working directory itself outside a repository), for `layers` the
  repository holding the source. From a parent checkout whose package sits in
  a nested checkout, the first three are the parent's records and `layers` the
  nested checkout's, as each gate's own verbs read them. Outside a repository
  `layers` refuses to run, so status shows its baseline and audit as `none`.
  For each gate it shows whether its baseline exists, its size (rows
  for `oo` and `coupling`, the total for `suppressions`, edges for `layers`),
  and the timestamp and action (`verdict`, or `update` when the entry names
  none) of the last audit entry: the newest by timestamp, the one `log` prints
  last, not the file's last line. Then the goal: how many
  `[tool.oo-ratchet.goal.*]` checks are declared and how many are met, as
  `goal show` measures them. Each baseline is decoded by its gate's own
  decoder, so status refuses what the gate refuses and reads what the gate
  reads: a suppressions total that is a float, or missing, reads as the gate
  reads it. The oo and coupling audits are decoded as those gates decode them;
  the suppressions and layers gates never decode their audits, so status reads
  them as `suppressions log` does, any JSON object per line. The suppressions
  gate's relax ledger (`suppression-relax.json`), when it is there, is decoded
  as `suppressions check` loads it and nothing of it is shown but its legacy
  name, when it was read from the repository root; a malformed one exits 2
  naming the file, and an absent one is not an error. Blank audit lines
  are skipped, an audit entry with no `verdict` (or a `null` one) shows
  `update`, and one with no `ts` shows `?` (`null` under `--json`). Only a
  path with no directory entry at all is `none`. A path that has one must be
  a regular file or a symbolic link to one, checked before it is opened: a
  dangling symbolic link, a FIFO, a directory or a device exits 2 naming the
  file (`not a regular file`), and is never read as absent nor passed over for
  the legacy path. A file an older version kept in the repository
  root (`.oo-baseline.json` and the like) is read where it is when the state
  directory has none, and the line names it: `baseline 12 rows (legacy
  .oo-baseline.json)`; a legacy relax ledger is named at the end of the
  suppressions line, `(legacy .suppression-relax.json)`. status never moves it; the next gate run does. A
  source that does not exist exits 2 with `Not found: <path>`, and a source
  that is a file exits 2 with `Not a package directory: <path>`, as `goal
  show` refuses them. Exit 2, with the error, also follows a state file that
  cannot be opened (a permission error included) or does not decode
  (`null`, a non-object, a non-numeric metric, a malformed audit line, an
  integer of more than 4300 digits, named with its file); a `.punt-labs` or `.punt-labs/oo-ratchet` that is a
  symbolic link, or a state file both in the root and in the state
  directory, which the gates refuse with the same message; and a goal `goal
  show` refuses, a malformed `[tool.oo-ratchet.goal.llm]` table and an empty
  `[tool.oo-ratchet.goal]` table included. Only a missing goal table is `none
  declared`.
  `--json` prints `{"gates": {"oo": {"baseline": N, "unit": "rows",
  "last_audit": {"ts": ..., "action": ...}, "legacy": [...]}, ...}, "goal":
  {"checks": N, "met": M}}`; `baseline`, `last_audit` and `goal` are `null`
  when absent, and `legacy` lists the legacy root files read (baseline, audit
  and, for `suppressions`, the relax ledger), `[]` when none.
- `enable [--scope local|project]` turns oo-ratchet on in the git repository
  holding the working directory, so that a coding agent there knows how to use
  it. `disable [--scope local|project]` turns it off. The default is `local`:

  | Scope | For | Guide and `enabled` marker | Import line, in |
  |-------|-----|----------------------------|-----------------|
  | `local` | you, in this checkout; nothing to commit | `.punt-labs/local/oo-ratchet/` | `@.punt-labs/local/oo-ratchet/CLAUDE.md` in `CLAUDE.local.md` |
  | `project` | everyone who clones; commit the changes | `.punt-labs/oo-ratchet/` | `@.punt-labs/oo-ratchet/CLAUDE.md` in `CLAUDE.md` |

  `enable` writes the agent guide shipped with the installed version as
  `CLAUDE.md` in the scope's directory (a guide already there is kept), an
  empty `enabled` marker beside it, and the import line in the host file, which
  it creates when there is none. The line goes among the other top-level
  `@.punt-labs/<tool>/CLAUDE.md` lines in code-point order, or at the end of
  the file when there are none. A copy inside a code block does not count.
  `disable` removes the scope's line and marker, and the host file too when
  that leaves it empty (a link stays, its target emptied). A copy of the line
  inside a code block is not an import: `disable` leaves it and the block as
  they are. The guide, the baselines and the audit files
  stay. Neither scope touches the other's files.

  `enable --refresh` rewrites a deposited guide that differs from the installed
  version's, at the scope given, and lists it; a guide that matches is left and
  nothing is reported changed for it. Run it after an upgrade. A local
  `--refresh` in a project-enabled repository changes no guide and names the
  project command.

  In a repository enabled at project scope, local `enable` writes none of
  those files, because the project's cover the checkout. Local `disable` there
  also writes `.punt-labs/local/oo-ratchet/disabled`, which records that this
  checkout is off; the project's guide still loads from `CLAUDE.md`, and the
  command says so. Local `enable` removes that marker.

  Local scope is meant for files git ignores, so ignore `.punt-labs/local/`
  `CLAUDE.local.md` and `.claude/settings.local.json`. When git would commit one of them (not ignored, or
  already tracked), the command still writes it, exits 0 and prints one warning
  on stderr naming the files and the three ignore lines:

  ```text
  oo-ratchet: warning: git would commit CLAUDE.local.md; add these lines to .gitignore: .punt-labs/local/, CLAUDE.local.md and .claude/settings.local.json (and git rm --cached a file already tracked)
  ```

  A link is judged by the file it names. `enable` warns on every run while this
  holds; `disable` warns about the files it changed.

  `enable` also adds these permission rules to the scope's Claude Code settings
  file, `.claude/settings.local.json` or `.claude/settings.json`, each in its
  sorted place; every other key, its order and its value stay:

  | List | Rules |
  |------|-------|
  | `permissions.allow` | `Bash(oo-ratchet:*)`, `Skill(oo-ratchet:*)` |
  | `permissions.ask` | `Bash(oo-ratchet <verb>:*)` for `install`, `uninstall`; `Skill(oo-ratchet:setup)` |

  oo-ratchet adds no rule that makes `enable` or `disable` prompt, and the
  `/oo-ratchet:enable` and `/oo-ratchet:disable` commands approve the command they
  run. A rule you wrote yourself still applies. `enable` records the
  rules it added in `granted.json` in the scope's directory, and `disable`
  removes only those, by exact value, so a rule you had before stays. `enable`
  and `disable` also remove these retired `ask` rules when the scope's record
  names them: `Bash(oo-ratchet enable:*)`, `Bash(oo-ratchet disable:*)`,
  `Skill(oo-ratchet:enable)` and `Skill(oo-ratchet:disable)`. A local `enable`
  does so even when the project is enabled, and never edits `settings.json`.
  When the record is missing or unreadable, neither removes a rule: `disable`
  says so, `enable` is silent, and a retired rule keeps prompting until you
  delete it from the settings file by hand. A settings file that does not parse exits 2 and is left untouched.

  `claude` answers "already" from every scope together and then writes nothing.
  When the scope's settings file has no entry after that answer, the command
  switches the plugin the other way and back, so the file records it for a clone.
  When the entry is still missing, it exits 1. Only `claude` writes
  `enabledPlugins`. What it writes counts among the changes.

  When your own `.claude/settings.local.json` holds an entry for the plugin and
  the project's file holds none, `claude` will not write the project's entry:
  the command exits 1 and asks you to remove `oo-ratchet@punt-labs` from
  `enabledPlugins` in the local file and run it again. When the switch back
  fails twice, the error says the file now holds the opposite choice, and it is
  not listed among the files to commit.

  A settings file holding a key twice is treated as one that does not parse.

  A link that cannot be opened, because a directory before a `..` in its target
  is missing, cannot be written: `enable` exits 2 naming the link and its target.
  `disable` leaves such a host or settings file, and the file behind it, alone;
  at a file it has to write, such as the local `disabled` marker, it exits 2 too.

  Then `enable` and `disable` run `claude plugin enable` or `disable
  oo-ratchet@punt-labs --scope <scope>` at the repository root. Without `claude`,
  or without the plugin installed, they print the command to run and succeed.
  When `claude` fails, the files stay changed, the error is printed and the exit
  status is 1.

  Neither writes one of these files, or a lock file, through a symbolic link that
  leads outside the repository, the file itself or a directory on the way to it:
  the run exits 2, names the link and where it leads, and writes nothing. The
  scope's settings file is refused even when its rules need no change, because
  `claude` writes it too. git's own `info/exclude` is written wherever git keeps
  it. A link that stays inside the repository keeps working, and `disable` still
  removes a marker that is itself a link, never the file it names.

  Both change no other byte of the host file, keep its line ends and mode, and
  write through a link to the file it names. `enable` adds a newline first when
  the file does not end in one, and `disable` leaves it. A run with nothing to
  change writes nothing. A run that changes something holds the lock
  `.CLAUDE.md.punt-import.lock` (local: `.CLAUDE.local.md.punt-import.lock`),
  shared with other tools that edit the file. The lock file stays: removing it
  would let a tool already waiting on it and a newer one both write. When git
  does not ignore it, the run adds `.*.punt-import.lock` to `.git/info/exclude`,
  which no commit carries. Neither runs `git add` or `git commit`; each prints
  what changed:

  ```text
  $ oo-ratchet enable --scope project
  oo-ratchet enabled (project scope). Commit these changes:
    created .punt-labs/oo-ratchet/CLAUDE.md
    created .punt-labs/oo-ratchet/enabled
    created CLAUDE.md
    created .punt-labs/oo-ratchet/granted.json
    created .claude/settings.json
  Claude Code plugin oo-ratchet@punt-labs is on (project scope).
  $ oo-ratchet enable
  oo-ratchet is already enabled for the project; nothing changed.
  Claude Code plugin oo-ratchet@punt-labs is on (local scope).
  ```

  `disable --scope project --opt-out` also writes the committed file
  `.punt-labs/oo-ratchet/opt-out`, which records that the project stays off. Its
  content, if any, is a note and is not read. While it exists, `enable` in either
  scope exits 2, names the file and writes nothing. `enable --scope project
  --clear-opt-out` removes it and enables; so does deleting the file and running
  `enable`. Both options are refused without `--scope project`.

  Under `--json` each prints `{"ok": true, "enabled": true, "scope": "local",
  "changed": [{"path": ..., "change": "created"}, ...], "commit": [...]}`, with
  `enabled` `false` for `disable`, `change` one of `created`, `updated` and
  `removed`, `commit` the changed paths at project scope and `[]` at local
  scope, `plugin` one of `on`, `off`, `skipped` and `failed`, `note` the
  message about rules left in place or `""`, and `not_ignored` the local files git would commit, `[]` when none. Exit 0 when done or nothing was to do. Exit 2, with `oo-ratchet:
  error: <message>` on stderr (and `{"error": ...}` under `--json`), for an
  unknown scope, outside a git repository, when the host file cannot be read or written (a read-only
  file included) or `enable` would append inside an unclosed code fence, and
  when another file cannot be written. Files are checked before anything
  changes; the message ends with the changes already made, or `nothing was
  changed`.
- `install [--no-plugin]` registers the Claude Code plugin
  `oo-ratchet@punt-labs` at user scope from the marketplace
  `punt-labs/claude-plugins`. It first reads `claude plugin list --json`, where
  the plugin is the entry whose `id` is `oo-ratchet@punt-labs` and whose
  `scope` is `user`, enabled or not; a project-scope or local-scope entry, or
  `oo-ratchet@punt-labs-dev`, is not it. A listing that fails or is not a JSON
  list of objects exits 1 before anything changes. It then reads
  `claude plugin marketplace list --json`.
  A marketplace is from `punt-labs/claude-plugins` when its entry is a `github`
  or `git` source naming that GitHub repository, in any letter case, as
  `owner/repo`, an `https://` or `http://` URL, a `git@github.com:` address or
  an `ssh://git@github.com/` URL, with or without `.git` or a trailing slash; a
  `directory` or other source type never is. Then,
  with no marketplace named `punt-labs` it runs `claude plugin marketplace add
  https://github.com/punt-labs/claude-plugins.git`; with one from
  `punt-labs/claude-plugins` it runs `claude plugin marketplace update
  punt-labs` and no `add`: an existing registration keeps its source, because
  the `claude` CLI offers no way to switch it without removing the plugins;
  with one of that name from any other source it exits 1, names both sources,
  and leaves it as it is. A failed `update` exits 1 with `claude`'s output and
  the command to run to see the cause. It uninstalls
  the plugin when the first listing had it, installs it with `--scope user`,
  and checks that the list now has it. Output a `claude` command prints that
  is not UTF-8 is read with each bad byte replaced, so a garbled listing exits
  1 as one that is not JSON. Every `claude` command runs with stdin from /dev/null and
  the caller's environment. Git configuration is never written. The plugin is skipped,
  with exit 0 and the reason, under `--no-plugin`, when `OO_RATCHET_NO_PLUGIN`
  is exactly `1`, or when `claude` or `git` is not on PATH; the message ends
  `Add it later with: oo-ratchet install`. Any other non-empty value of
  `OO_RATCHET_NO_PLUGIN` (`true`, `yes`, `0`) installs the plugin and prints
  `OO_RATCHET_NO_PLUGIN is '<value>'; only 1 skips the plugin, so it is
  installed` on stderr. A `claude` command
  that fails exits 1 with its message (stderr, then stdout).
- `uninstall` runs `claude plugin uninstall oo-ratchet@punt-labs --scope user`
  when `claude plugin list --json` has the user-scope entry. No user-scope
  entry, or no `claude` on PATH, is success; a project-scope entry is left as
  it is. Then, whether it removed the plugin or found none, it reads `claude
  plugin list --json` again, every scope counted: while any entry's `id` ends
  with `@punt-labs` the `punt-labs`
  marketplace is kept. When none is left it reads `claude plugin marketplace
  list --json` and runs `claude plugin marketplace remove punt-labs` when that
  marketplace comes from `punt-labs/claude-plugins` (the same sources `install`
  accepts); one of that name from any other source is left as it is. The
  message says which happened. A listing that fails or is not a JSON list of
  objects, a failed plugin removal or a failed marketplace removal exits 1;
  a failure after the plugin was removed says so, and running `uninstall`
  again finishes the marketplace step. The CLI itself is removed with
  `uv tool uninstall punt-oo-ratchet`.
- `doctor` checks the installation.
- `version` prints `oo-ratchet <version>` (with `--json`,
  `{"name": "oo-ratchet", "version": "<version>"}`).

`install` and `uninstall` print `{"ok": true, "plugin": ..., "message": ...}`
under `--json`. A failure prints `oo-ratchet install: error: <message>` (or
`uninstall`) on stderr, and under `--json` also `{"error": ...}` on stdout.

`install.sh` decides itself whether to skip the plugin: `--no-plugin`,
`OO_RATCHET_NO_PLUGIN` exactly `1`, no `claude` or no `git` on PATH. It then
runs `oo-ratchet install`, with `--no-plugin` when it skips, and always runs
`oo-ratchet doctor`. A skipped plugin ends with `oo-ratchet CLI installed and
working; plugin skipped (<reason>)` and how to add it later; an installed one
ends with `punt-oo-ratchet is ready!`. It exits 1, with a last stderr line
`install.sh: failed: ...` naming the step, when `oo-ratchet install` failed
(with or without `--no-plugin`), or when `doctor` failed; `doctor` runs in
every case. It exits 0 otherwise. An
unknown option exits 2.

`status` and `doctor` also say whether oo-ratchet is on in the checkout. It is
on when a project or local `enabled` marker is there, with no project
`opt-out` and no local `disabled` marker. Both add an `enabled` line, and under
`--json` an `enablement` object with `on`, `scope` (`project`, `local` or `null`),
`opted_out` and `decided_by` (the deciding file, or `null`). Off is not a
failure. `doctor` also has a `plugin` check, which warns when the Claude Code
plugin is not on in this repository, and fails the `enabled` check when the state
cannot be read.

### Global options

| Option | Meaning |
|--------|---------|
| `-h`, `--help` | Print the usage of the program, a noun or a verb, as text even with `--json`, and exit 0 |
| `-v`, `--verbose` | Echo diagnostic logging to stderr |
| `-q`, `--quiet` | Echo only errors to stderr |
| `--json` | Print exactly one JSON value on stdout |
| `--install-completion` | Install shell completion for the current shell (before the noun only) |
| `--show-completion` | Print the completion script for the current shell, to copy or customize (before the noun only) |

The global options go before the noun (`oo-ratchet --json oo show`) or after
the verb (`oo-ratchet oo show --json`), never between the noun and the verb.
`-v` and `-q` together are a usage error.

### Exit codes and messages

| Exit | Meaning |
|------|---------|
| 0 | Pass, or a view that printed what was asked |
| 1 | A check failed: a regression, a missing improvement, a refused write, or unreadable state; `oo show` and `coupling show` also exit 1 when a file misses a target |
| 2 | A usage or input error: an unknown verb or option, a missing required option, a source that does not exist (`Not found: <path>`), a path outside the repository, an incomplete scan |
| 130 | Interrupted with Ctrl-C |
| 129, 143 | Told to stop by SIGHUP (the terminal closed) or SIGTERM (`timeout`, a CI runner, an agent harness). The run removes its temporary files first, as Ctrl-C does. Under `nohup` SIGHUP stays ignored |

`oo-ratchet` with no arguments, or with only global options such as
`oo-ratchet --json`, prints the help as text and exits 0. A noun without a
verb is a usage error, exit 2, that names the verbs. A usage error prints two
lines on stderr:

```text
$ oo-ratchet oo
oo-ratchet: error: oo needs a command: show, check, update, reconcile, audit, rebaseline, relax, log
Run oo-ratchet -h, or the command with -h, for its usage.
```

A refused input prints `oo-ratchet <noun> <verb>: error: <message>` on stderr,
for example `oo-ratchet oo check: error: outside the repository at <root>:
/nonexistent/pkg (nothing written)`. Under `--json` stdout still holds one
JSON value. A run that reached no verdict (a usage error, a refused input,
unreadable state) prints `{"error": "<message>"}`. A run that reached a
verdict, passing or failing, prints its report: an object with `command`,
`exit` and `report` (the report lines). A fail-closed verdict, such as
`FAIL: cannot resolve --base-ref REF and --require-base is set`, is a
failing verdict and prints as a report with `exit` 1. Some commands print their own JSON
document instead of a report object, and it has no `exit` field: `show` of
`oo`, `coupling` and `suppressions` (the scores, and an error row for each file
that could not be read), `layers show`, `design list`, `design diff`, `design
check`, every `goal` verb, `doctor` and `version`. Read their exit status, not a field: a
view whose scan was incomplete still prints its document and exits 2. Gate verdict lines (`PASS`, `FAIL: ...`) go to stdout.

### What exit 0 proves

Every command finishes its work before it exits; none queues work for later.
So exit 0 always means the work was performed, never only accepted. What
the work proves depends on the verb:

| Command | Exit 0 proves |
|---------|---------------|
| `oo check`, `coupling check`, `suppressions check` | Every selected source file was scanned and the gate's rule held against the base. Some cases pass with less. With no base and no baseline in the tree, the run is a first adoption and passes with nothing compared (`first-adoption bootstrap pass`); `--require-base` makes that case exit 1. A base that resolves but carries no baseline also passes with nothing compared, even under `--require-base`: as a first adoption when neither the base nor `origin/main` has one, and under `--tripwire` as the one adoption merge when the tree has the baseline. `--allow-no-improvement` waives the `oo` must-improve rule, so only the absence of regressions is proven; and in `advise` mode a measured failure exits 0, its report still printing `FAIL`. A base that does not resolve while a baseline is in the tree exits 1, and so does a `--base-ref` outside any git repository |
| `layers check` | Every module was scanned; no forbidden import exists outside the baseline; every baselined import still violates; every module matches a layer and every layer a module; and the layer policy did not widen against the base unless `--allow-config-change` was given ([LAYERS.md](LAYERS.md)). With no base, no move or policy widening is compared. `advise` mode is as above |
| `oo update`, `oo reconcile`, `coupling update`, `suppressions update`, `layers update` | The baseline file was replaced and its audit line appended, both on disk. When the audit line cannot be written, the previous baseline is restored and the command exits 1; only if that restore also fails can the new baseline stay without its audit line, and the command still exits 1 |
| `rebaseline`, `relax` (`oo`, `coupling`, `suppressions`; `layers` has neither) | The same, with the reason or justification recorded in the audit line. `suppressions relax` writes its per-file ceiling to `suppression-relax.json`, not to the baseline, and appends the audit line |
| `oo audit` | Every scored file has a baseline row |
| `oo show`, `coupling show` | The scores were printed, and every file meets every target (a file that misses one exits 1) |
| `suppressions show`, `layers show`, `layers suggest`, every `log` | The view was printed from a complete scan or a readable file; a `log` with no audit file prints `No audit log found`. It proves nothing about whether a check would pass |
| `design list`, `design diff` | The findings were printed. These are advisory: findings of any kind still exit 0 |
| `design check` | The change adds no finding of a gate-capable rule. Findings that existed at the base do not count |
| `goal show` | Every check in `enforce` mode is within its allowance. An `advise` check over its allowance prints `NOT MET` and still exits 0 |
| `goal summary` | The movement was measured at every commit on the path, and the last commit meets every `enforce` target |
| `goal propose` | The model's plan was printed, and its answer on the shortlisted code smells when there were any; or there was nothing to propose and the output says so; or, under `--dry-run-prompt` or `--shortlist`, the requests or the shortlist were printed and no model was called. It changes no file and proves nothing about the plan or the smells |
| `goal guide`, `version` | The text was printed |
| `status` | The source is a package directory; under each gate's own root (the working directory's repository for `oo`, `coupling` and `suppressions`, the source's repository for `layers`) the state layout is one the gates accept, and every state file that is there, in the state directory or at its legacy root path, was a regular file (or a link to one) and was opened and decoded by its gate's own decoder: each baseline, each audit, and the suppressions relax ledger; and the goal table, when present even empty, was validated and measured as `goal show` loads it. Only a path with no directory entry is reported as `none`, and only a missing goal table as `none declared`; that is not a failure, and it proves nothing about whether a check would pass |
| `enable` | The scope's guide matches the installed version, its marker is there and its host file has the import line at top level; or, for `local` in a project-enabled repository, no `disabled` marker is left. Nothing was committed |
| `disable` | The scope's marker is gone and its host file has no top-level import line; for `local` in a project-enabled repository the `disabled` marker is there. Nothing was committed |
| `install` | `claude plugin list --json` has `oo-ratchet@punt-labs` at `user` scope after the install, and the `punt-labs` marketplace comes from `punt-labs/claude-plugins`; or the plugin was skipped and the output names the reason (`--no-plugin`, `OO_RATCHET_NO_PLUGIN=1`, no `claude` or no `git` on PATH) |
| `uninstall` | `claude plugin uninstall oo-ratchet@punt-labs --scope user` succeeded and the list read again after it printed a JSON list; when that list held no `@punt-labs` plugin in any scope, `claude plugin marketplace list --json` also printed a JSON list, and `claude plugin marketplace remove punt-labs` succeeded when it ran (the marketplace from `punt-labs/claude-plugins`); while a `@punt-labs` plugin remains, the marketplace listing is not read; or `claude plugin list --json` printed a JSON list with no user-scope `oo-ratchet@punt-labs` entry, and the same marketplace step ran and succeeded; or there is no `claude` on PATH. A project-scope entry is not touched |
| `doctor` | No check reported `FAIL`. A check that reports `warn` does not change the exit code |

### Options every gate verb takes

| Option | Meaning |
|--------|---------|
| `SRC...` | Package directories or namespace portions to scan (default: the configured roots, see [Namespace Workspaces](#namespace-workspaces)) |
| `--namespace NS` | Join the roots of this top-level namespace into one scan |

`goal guide`, `enable`, `disable`, `install`, `uninstall`, `doctor` and
`version` take neither.

### Base and write options

Each verb's table below lists which of these it takes.

| Option | Meaning |
|--------|---------|
| `--base-ref REF` | The comparison base commit |
| `--require-base` | Fail if the base cannot be resolved |
| `--tripwire` | Post-merge push mode: an absent base baseline is the one-time adoption merge and passes |
| `--allow-ci-write` | Permit writes when `GITHUB_ACTIONS=true` |
| `--source REF` | The PR or issue the audit entry records |

### `oo`

| Verb | Options | Does |
|------|---------|------|
| `show` | `--per-file` | Print the OO scores against the targets; writes nothing. Exit 1 if a file misses a target. `--per-file` adds the per-file breakdown |
| `check` | `--base-ref`, `--require-base`, `--tripwire`, `--allow-no-improvement` | Compare touched files with the base: exit 1 if a metric regressed or none improved. `--allow-no-improvement` waives the must-improve rule; regressions still fail |
| `update` | `--base-ref`, `--require-base`, `--allow-ci-write`, `--source` | Record the touched files' scores in the baseline after a passing check |
| `reconcile` | `--allow-ci-write`, `--source` | Bring the baseline in line with the source, never loosening a row |
| `audit` | | Exit 1 if a scored file is missing from the baseline |
| `rebaseline` | `--reason TEXT` (required), `--file PATH` (repeatable), `--allow-ci-write`, `--source` | Reset the baseline, audited: the source's rows, or only each `--file` |
| `relax` | `--file PATH` (required), `--justify TEXT` (required), `--allow-ci-write`, `--source` | Record a justified waiver for one file's scores, audited |
| `log` | | Print the audit history, oldest first by timestamp; a row without one comes first |

### `coupling`

| Verb | Options | Does |
|------|---------|------|
| `show` | `--per-file` | Print the coupling scores against the targets; writes nothing. Exit 1 if a file misses a target |
| `check` | `--base-ref`, `--require-base`, `--tripwire` | Compare touched files with the base: exit 1 if a metric regressed |
| `update` | `--base-ref`, `--require-base`, `--allow-ci-write`, `--source` | Record the touched files' scores in the baseline after a passing check |
| `rebaseline` | `--reason TEXT` (required), `--file PATH` (repeatable), `--base-ref`, `--require-base`, `--allow-ci-write`, `--source` | Reset the baseline, audited: the source's rows, or only each `--file`. `--base-ref` names the commit whose committed caps it reads. A `--base-ref` that does not resolve, or `--require-base` with no base, writes nothing and exits 1 |
| `relax` | `--file PATH` (required), `--justify TEXT` (required), `--base-ref`, `--allow-ci-write`, `--source` | Record a justified waiver for one file's scores, audited. `--base-ref` names the commit whose committed caps it compares with |
| `log` | | Print the audit history, oldest first by timestamp; a row without one comes first |

### `suppressions`

| Verb | Options | Does |
|------|---------|------|
| `show` | `--per-file` | Print the suppression counts; writes nothing |
| `check` | `--base-ref`, `--require-base`, `--tripwire` | Compare the total with a scan of the base: exit 1 if it rose |
| `update` | `--base-ref`, `--require-base`, `--allow-ci-write` | Record the counts in the baseline, if `check` would accept them |
| `rebaseline` | `--reason TEXT` (required), `--allow-ci-write`, `--source` | Reset the baseline to the current counts, audited; it may rise |
| `relax` | `--file PATH` (required), `--justify TEXT` (required), `--base-ref`, `--allow-ci-write` | Waive one file's rise for this change, justified and audited |
| `log` | | Print the audit history, oldest first by timestamp; a row without one comes first |

### `layers`

| Verb | Options | Does |
|------|---------|------|
| `show` | | Print every forbidden import and each module's ring; writes nothing |
| `check` | `--base-ref`, `--require-base`, `--tripwire`, `--allow-config-change` | Exit 1 on a forbidden import that is not in the baseline |
| `update` | `--allow-ci-write`, `--source`, `--allow-config-change` | Adopt the first baseline, then shrink it; never adds a forbidden import |
| `suggest` | | Print a starter ring table and the reason for each module; writes nothing and is never applied |

`--allow-config-change` accepts a layer policy that widens imports. The gate
is specified in [LAYERS.md](LAYERS.md).

### `design`

| Verb | Options | Does |
|------|---------|------|
| `list` | `--layers FILE` | Print every finding; exit 0 |
| `diff` | `--base-ref REF` (required), `--layers FILE` | Print the findings the change adds and removes since the merge base of REF and `HEAD`, and the per-file metric deltas; exit 0 |
| `check` | `--base-ref REF` (required), `--layers FILE` | As `diff`, but exit 1 when the change adds a finding of a gate-capable rule (`layer-import`, `size-cap`, `thick-entry`, `unlayered-module`, `stateless-single-method`, `hollow-class`, `split-class`, `private-bundle`, `near-copy`, `empty-subclass`, `thin-wrapper`, `misplaced-class`) |

`--layers FILE` names a TOML layer table to use instead of the configured one.
The rules are specified in [DESIGN.md](DESIGN.md).

### `goal`

| Verb | Options | Does |
|------|---------|------|
| `show` | `--next N` (default 3), `--all`, `--cause ID`, `--base-ref REF`, `--fail-on-loosened` | Print each check's gaps against its allowance and the next fixes; exit 1 when an enforced check is not met. `--base-ref` warns if the goal loosened since REF; with `--fail-on-loosened` that exits 1. `--fail-on-loosened` without `--base-ref` exits 2 |
| `summary` | `--since SHA` (default: where the branch left main) | Print how the code moved since a commit, measured from git history, each commit against [its own goal tables](CONFIGURING.md#goal-summary-and-guide) |
| `propose` | `--cause ID`, `--dry-run-prompt`, `--shortlist` | Ask a model for a step-by-step plan to fix the next cause and, without `--cause`, about [code smells](#smells-the-advisor-judges); `--dry-run-prompt` prints the requests and sends nothing |
| `guide` | | Print the instructions the improve command follows |

When `HEAD` declares `layers`, `goal summary` counts the layer rules there at
every commit, so a commit that had only a `design` table shows a lower design
count than `goal show` printed then.

#### Smells the advisor judges

Three of Fowler's smells need a reader's judgement, so they are not design
rules: `design list` and `design check` never report them. `goal propose`
without `--cause` shortlists places from the syntax, then asks the model about
those places only, in one further request.

| Smell | Shortlisted | Most | The model judges |
|-------|-------------|------|------------------|
| Mysterious Name | a variable, parameter, caught name, function or method named `data`, `info`, `tmp`, `temp`, `mgr`, `obj`, `do_it`, `stuff` or `thing`; a variable or parameter name of one or two letters bound outside a loop or comprehension, conventional names left out. Attributes and import aliases are not read | 15 | whether the name says what the code does, and a better name |
| Comments | inside a function body, a comment of three or more lines, or one followed by five or more lines of code of that function | 10 | whether it explains what the code does where a named function would, as opposed to why |
| Alternative Classes with Different Interfaces | two classes that one union (`A \| B` or `Union[A, B]`, at any depth, quoted or not) accepts, or one function returns or binds to the same name; each with a public method, inherited ones counted, that the other lacks; errors, interfaces, a class and its ancestor, and a class with a base outside the project are left out | 5 | whether the methods do the same job under different names |

A short name is conventional, in any letter case and wherever it is bound, when
it is `e`, `f`, `i`, `j`, `k`, `n`, `x`, `y`, `z`, `t`, `fd`, `id`, `io`, `ok`,
`db`, `os`, `re` or `ws`, or names a type variable. Two more conventions leave
a name out: a lambda's parameters are not judged, and neither is the length of
a function's parameter or local whose name starts with an underscore, which says
it is unused.

The caps bound the request: each place shows at most 20 lines of at most 160
characters. On this tool's own package the scan shortlists 15 names, 10
comments and no class pair, a request of about 25,000 bytes, under the default
`max-prompt-bytes` of 60000. A file that does not parse is left out of the
shortlist, with one line in the diagnostic log and on stderr.

A place the repository has looked at and left is recorded in the
`reviewed` list of `[tool.oo-ratchet.goal.design-advisory]`, with the smell's
name as the `rule`, and the `path` and `symbol` the output prints. It is left
out of the shortlist and the next place moves up
([Recording a Reviewed Design Finding](CONFIGURING.md#recording-a-reviewed-design-finding)).

Within a cap the clearest or largest come first: the two kinds of name take
turns, then the widest scope; the longest comment with its code; the pair used
in the most positions. When the places still do not fit in `max-prompt-bytes`,
the last are left out and the output counts them, in a dry run too. A file that `exclude` hides,
or that is outside the project, is neither shortlisted nor sent.

For each smell the output gives the smell, the symbol with its file and line,
the reason and one concrete change. The smell, symbol and place come from the
scan; the reply only names a place by number, and an unknown number or an empty
reason is `bad_reply`. `--shortlist` prints the places and why each was picked,
needs no key and sends nothing; it takes no `--cause` and no
`--dry-run-prompt`. `--json` adds a `smells` object to the result when anything
was shortlisted.

The exit code is 1 when the model gave no usable plan or no usable smell
answer, or under `--dry-run-prompt` when not even one place fits in the
request. A plan that was printed stays printed when only the smell request
fails. Smells change no gate's result.

## Targets and Counting Rules

The OO targets are fixed in
[`oo/thresholds.py`](../src/oo_ratchet/oo/thresholds.py), not configurable.
These are absolute targets for new files, not permission to regress an
existing file that is already below a cap. Existing debt may remain unchanged
or improve; `update` never loosens a recorded metric, even within a cap,
except the ceiling metrics `module_size`, `max_params`, `complexity_excess` and `max_complexity` under their targets (below).

| OO baseline field | Target | Computation |
|-------------------|--------|-------------|
| `encapsulation_ratio` | >= 1.0 | Private `self` attribute assignments / all such assignments; 1 if none |
| `max_params` | <= 5, ceiling | Parameter count of the longest signature among every `def` / `async def`, the `self` or `cls` receiver left out; 0 if no functions |
| `max_complexity` | <= 10, ceiling | Maximum function cyclomatic complexity; 0 if no functions |
| `complexity_excess` | <= 5, ceiling | Sum, over every `def` / `async def`, of its cyclomatic complexity above 5, for each 100 code lines of the module: the sum times 100 divided by `module_size`. A module of 100 code lines or fewer counts as 100, so its score is the plain sum. A function at or under 5 adds 0. One function at the limit of 10 holds 5, so a module of 100 lines is allowed one and a module of 400 lines four. Adding or removing a trivial function changes it only by the lines added |
| `module_size` | <= 400, ceiling | Physical lines carrying code tokens, excluding docstrings |
| `init_violations` | == 0 | Explicit synchronous `__init__` methods on non-dataclass classes |
| `public_attr_violations` | == 0 | Assignments to `self` attributes not starting with `_` |
| `future_annotations` | == 1 | Presence of `from __future__ import annotations` |

`oo show` prints one row per metric for the whole package. For
`max_complexity`, `complexity_excess`, `module_size`, `init_violations` and
`public_attr_violations` that row is the worst module's value, and for
`future_annotations` the lowest; `max_params` is the longest signature of any
module, and `encapsulation_ratio` is the mean over modules. `check` and `update` always compare file by file.

`module_size`, `max_params`, `complexity_excess` and `max_complexity` are
ceilings, not ratcheted values. Under its target (400 code lines, 5
parameters, 5 complexity excess for each 100 lines, 10 for the most complex
function), a metric may rise without a regression and falling is not an
improvement; over its target, any rise regresses and any fall improves.
Comparing module size file by file rewarded splitting cohesive code into tiny
modules; the longest signature at or under 5 is no defect, whichever way it
moves; complexity excess of 5 or less for each 100 lines is one function at
the limit of 10, or the same amount spread over several, which is not worth a
comparison; comparing the most complex function refused a method moved onto
the class that owns its data, when that took a file from 1 to 2.

Complexity excess is counted for each 100 code lines because a fixed
allowance contradicted the size target: it failed half the modules over 300
lines, which the size target allows, and no module under 50. The cost is that
a module over the target scores worse when plain lines are deleted from it and
better when lines are added. Lower it by moving a decision out of a function,
not by adding lines.

The longest signature replaced the average of parameters as the target. An
average hid a function of 16 parameters behind short ones, and adding
functions without parameters lowered it. The JSON report of `oo show` still
carries `avg_params` for each file; it is not a target and not in the baseline.

Module shape is not gated. `oo show --json` still reports `method_ratio`,
`class_to_func_ratio` and `classes_per_module` per file, but no target applies
to them and baselines do not record them: requiring classes over functions and
few classes per module pushed code into one-class modules and functions
wrapped in stateless classes. The advisory `design` check reports those shapes
directly (`stateless-single-method`, `stateless-function-bag`), along with
responsibility problems such as `envied-data`, `feature-envy` and
`message-chain` (a function that reaches through one typed object into the
classes behind it). Those
findings measure design better than module size or shape does. Their precision
on adopter repositories is measured (see [Base-ref Design Ratchet](DESIGN.md#base-ref-design-ratchet)): only
`stateless-single-method` is gate-capable; `stateless-function-bag` stays advisory.
Three more gate-capable rules report classes that do not carry their weight:
`hollow-class` (the class is only ever built to call its one public method
once, alone or with private helpers that change no field, and rewritten as
functions none would take more than 4 parameters; or that one
method is a stored call on a field, or hands its work
to the module's functions), `split-class` (two or more subclasses of one
base that are each only built to call their one public method once, while
nothing uses the base as a type: the methods of one class) and
`private-bundle` (a small private fields-only
class held as a field by one class of its module). Two more judge a class
against the rest of the tree: `near-copy` (three or more small classes of one
package differ only in their data) and `misplaced-class` (a class alone in its
module that one other module uses). `empty-subclass` (a subclass of a class of
the tree that adds nothing to it) and `thin-wrapper` (a class of one field and
no behaviour that one class holds) are gate-capable too. Only a class the change itself adds is
refused as misplaced; an existing class that becomes misplaced, because another
user went away or its user got room for it, is not. A class of a renamed module
is excused only when it was already misplaced at the base, so a move that
misplaces it is refused. `too-visible` (a public class only its own
module uses) stays advisory, and so do `lone-implementation` (an interface whose one
implementing class is in its own package and layer, named nowhere else),
`refused-bequest` (a subclass that refuses a method of its base, or uses nothing
of it), `temporary-field` (a field construction leaves unset, one method sets
and one or two others read), `global-state` (a module-level name that
functions or methods change), `mutable-data` (a function that removes or
overwrites an entry of a parameter annotated as a collection; an unannotated
parameter is not read) and `shotgun-surgery` (three or more files that
most commits change together, read from git history by `design list` only; a
module and its own tests count as one file, and a file that two branches
account for differently is left out).
So do `loop-pipeline` (a `for` loop whose whole
body builds one value) and `insider-trading` (two classes or modules that use
each other's private names). [Advisory Design Check](DESIGN.md#advisory-design-check)
has their exact conditions.
Three rules are scoped by evidence so they do not report what the architecture
allows: `feature-envy` skips a parameter typed as a `typing.Protocol` class or an
`abc.ABC` class declaring an abstract-method decorator, defined in the project,
because behavior cannot move onto an interface (a `metaclass=ABCMeta` class, a
class abstract only through a project base, and a Protocol re-exported through
a relative import are still reported);
`concrete-cross-package-import` skips a concrete class imported from a
strictly inner ring of the fixed four-ring table, or, in a `domain` or
`adapters` module, from another top-level package of the same ring, and `domain-io` reports `io`
only when the module opens files with it, not for `io.StringIO` or
`io.BytesIO` (see [DESIGN.md](DESIGN.md)).

Parameter counts include positional-only, ordinary and keyword-only arguments,
exclude `*args` / `**kwargs`, and subtract a leading `self` or `cls`; no
functions gives 0. Complexity starts at 1 and adds one for each `if`, ternary,
`while`, `for`, `async for`, exception handler and `assert`; each boolean or
or-pattern alternative after the first; each comprehension plus its filters;
and each `case` (including `_`) plus its guard. Nested function bodies are
scored separately, not charged to the enclosing function; their headers are
still visited there. Encapsulation ratios round to 3 decimal places;
complexity excess rounds to 2 above 100 code lines and is a whole number at or
under them.

Encapsulation counts assignment occurrences, not unique fields: only direct
`self.x` targets of `Assign` / `AnnAssign` are collected, not augmented,
destructuring or reflective assignments. The `__init__` exemption recognizes
`@dataclass`, `@dataclass(...)`, `@module.dataclass` and
`@module.dataclass(...)`: a decorator whose last name is `dataclass`, called
or not.

[`code_lines`](../src/oo_ratchet/core/domain/code_lines.py) excludes blank lines,
comment-only lines, and module/class/function/async-function docstrings.
Trailing comments do not remove the code line. Non-docstring strings count,
including nonblank lines spanned by multiline strings; a docstring sharing a
line with real code does not remove that code. A physical line counts once.

[`_ClassKinds`](../src/oo_ratchet/oo/metrics.py) excludes these from the
reported, ungated `classes_per_module` (nested classes never count):

- Bases named `Protocol` or `TypedDict`.
- Bases named `Enum`, `IntEnum`, `StrEnum`, `Flag`, `IntFlag`, `ReprEnum`,
  `Exception` or `BaseException`, or whose names end in `Error`, `Exception`
  or `Warning`; later local subclasses of these exempt classes also qualify.
- Classes decorated with `dataclass`, with or without arguments.

This is syntactic name matching, including qualified final names and
subscripted bases, not import/type resolution. Implementations of a local
Protocol and subclasses of local dataclasses are not automatically exempt.

Coupling defaults come from
[`coupling/thresholds.py`](../src/oo_ratchet/coupling/thresholds.py):

| Coupling baseline field | Default target | Computation |
|-------------------------|----------------|-------------|
| `efferent_coupling` | <= 10, ceiling | Distinct internal modules resolved from top-level imports: relative imports and absolute imports that start with the package's name. `from pkg.sub import mod` and `from .sub import mod` count `sub/__init__.py` and `sub/mod.py`; a name that is not a module (`from . import NAME`, `from pkg import NAME`) counts the `__init__.py` that defines it. In a package (a root `__init__.py`, or a declared namespace) a bare `import logging` is Python's module, not the package's own `logging.py`; in a flat folder of scripts with neither, a bare `import sibling` is the sibling and `import sub.c` is `sub/c.py`. A package that has no `__init__.py` is read as a flat folder until its namespace is declared (`--namespace`, or `namespace` in `[tool.oo-ratchet]`) |
| `public_names` | <= 15 | Literal list/tuple `__all__` length, else public top-level definitions and simple assignment targets |
| `circular_imports` | == 0 | 1 for a module in an internal import cycle, otherwise 0. For cycles an import of `pkg.sub.mod` also reaches `pkg/sub/__init__.py`, which Python runs first; the packages the importing module is itself in are left out. These initializers do not count in `efferent_coupling` |
| `max_lcom` | <= 0.8, ceiling | Maximum eligible class LCOM; 0 if none |
| `avg_lcom` | <= 0.8, ceiling | Mean eligible class LCOM, rounded to 3 places; 0 if none. It has the target of `max_lcom` and is never above it, so it fails no file whose classes each meet the class limit |

Three kinds of file get wider limits, because the count is what the file is
for:

| Kind of file | `efferent_coupling` | `public_names` |
|--------------|---------------------|----------------|
| `__main__.py` | <= 20 | <= 100 |
| A module in the `entry` ring of `[tool.oo-ratchet.layers]` (the fixed four-ring form) | <= 20 | <= 15 |
| A package `__init__.py` that only lists names | <= 100 | <= 100 |

An `__init__.py` only lists names when its body holds nothing but a
docstring, imports, assignments to `__all__`, and `if TYPE_CHECKING:` blocks
of imports. The value given to `__all__` is written out: strings, lists and
tuples of them, and other names joined with `+`; a call or a comprehension
is code. One definition or one other assignment and it is judged as any
other module. Such a listing in the entry ring gets the listing's limits. A
repository without a layers table, or with the declared form, has no entry
ring; a layers table that cannot be read gives none, with a warning. A file's
kind is read from the working tree, so a change that moves a module into the
entry ring is judged by the wider limit in that same change; the `layers`
gate is what refuses moving a module outward without
`--allow-config-change`. All five
targets can be overridden for exact repository-relative paths
using the coupling `caps` table (see
[Configuring a Repo](CONFIGURING.md#coupling-settings); even `circular_imports`,
whose configured cap becomes a `<=` comparison). There is no global OO or
suppression threshold setting. `stateless-values` configures LCOM exemptions,
not a numeric target.

`coupling show` prints one row per metric, and each row is one judged value
beside the limit it is judged against. For `efferent_coupling`,
`public_names`, `circular_imports` and `max_lcom` that is one file: the
failing file with the largest value, else the file with the largest value. A
`__main__.py` with 13 imports reads `13.00 <= 20`. For `avg_lcom` it is the
mean of the files that have no configured cap for it, beside the default
limit; a file over its own cap is shown instead, beside that cap. The
`aggregate` of `coupling show --json` is not that row: it holds each metric's
largest value, and for `avg_lcom` the mean over every file, capped or not.
The two differ only for `avg_lcom` in a repository that caps it for a file.

`efferent_coupling` is a ceiling. At or under a file's limit (the default, the
value of its kind or its configured cap) the count may rise without a
regression, and falling is not an improvement; over the limit, any rise
regresses and any fall improves. Moving code into layers usually makes an outer
module import one more inner one; the `layers` gate judges the direction of
that import.

`max_lcom` and `avg_lcom` are ceilings by the same rule. A cohesion score at or
under its limit may move either way: a rise is not a regression and a fall is
not an improvement, so splitting a class that already meets its target earns
nothing. Both have the same limit: a lower one for the average failed a
file's only class at a score the class limit allows. A rise across the limit regresses, and over the limit any rise
regresses and any fall improves.

`public_names` is a ceiling too. A module at or under its limit may expose one
more name without a regression, so a new public function can go in the module
it belongs to; over the limit, any rise regresses and any fall improves.
`circular_imports` is compared value by value.

For all four ceiling metrics, a cap loosens a comparison only as far as the
comparison base's `pyproject.toml` already grants it (else the default limit). A change that
raises a file's cap and uses the room records the rise with
`coupling rebaseline --file PATH --reason TEXT`; once the cap is on the base, rises
under it pass by themselves. A cap tighter than the default that is on the base
still binds a change that deletes it, and follows its file through a rename. If
the base's coupling settings cannot be parsed, no import count and no cohesion
score may rise. A cap must be a finite number. A metric missing from a baseline row is compared with
the file's score at the comparison base; when the base tree does not have the file, it is judged by the
same limit and reported as `not in the base tree`.

[`LCOM`](../src/oo_ratchet/coupling/metrics.py) is the fraction of instance-method
pairs with disjoint sets of instance data attributes (public or private), rounded
to 3 places. It measures shared data only.

The instance is a method's first parameter, whatever it is called, or the first
name unpacked from `*args` when there is none. `__new__`, classmethods and
staticmethods are not given one: there it is each local they assign a new
instance of their own class (`super().__new__(cls)`, `object.__new__(cls)`,
`cls(...)`, the class called by name, each also as one item of a tuple
assignment), and a local named `self` that they assign. A parameter named `self` is the instance too
in a staticmethod, and after the first in `__new__` or a classmethod. A `__new__` that
allocates nothing is read with `self`. A nested function, lambda or class body
shares the instance unless it binds the name itself; a nested class's methods
have their own. A lambda of the class body is a method when it is bound to a
class name or passed to `property`. In the rules below, `self` stands for the
instance.

The stateless exemptions, and the design rules
`concrete-cross-package-import`, `stateless-single-method`,
`stateless-function-bag`, `near-copy` and `hollow-class`, read the instance this
way, so a store on `error._x` in a factory is a store of state.

Only a store on the instance as read above counts, and a class with none is
exempt as stateless. An instance reached in another way is not followed: for
example one taken with `self = args.pop(0)`, or the parameter of a
`cached_property(lambda self: ...)`.

- The methods counted are every `def` in the class body except
  `@staticmethod` and `@classmethod` ones. `__init__`, `__new__`,
  `__post_init__` and properties count like any other method. Fewer than two
  methods yields no class score.
- A method's set holds X for every `self.X` anywhere in its body, closures,
  lambdas and comprehensions included.
- A field that holds a bundle is read as the bundle's fields. A bundle is a
  top-level class of the same module with a private name, no base or
  metaclass, no method and at least one name bound in its body (`x: T` or
  `x = v`, a `ClassVar` included), whose name the module binds once. A field
  holds one when the class body annotates it with the bundle's name, alone or
  inside a type (`F: _Bundle`, `F: _Bundle | None`, `F: "_Bundle"`), when the
  class body binds it to a call of the bundle without an annotation
  (`F = _Bundle()`), when an
  instance method assigns a call of the bundle to it on its own `self`
  (`self.F = _Bundle(...)`), or when a method annotates the store
  (`self.F: _Bundle = value`), or when it stores a parameter annotated
  `_Bundle`, `"_Bundle"`, `_Bundle | None` or `Optional[_Bundle]` that the
  method never rebinds (`self.F = value`). A call of a top-level `def` of the
  module counts as a call of the bundle when the `def` is undecorated, is not
  `async`, is annotated to return the bundle and its name is bound once, a
  binding under any statement or through `global` included; a class-body value
  that calls a name the class body binds is not read. A conditional
  (`A if c else B`) counts when both branches are such calls or parameters, and
  a sequence assignment (`self.F, self.G = _Bundle(), 1`) pairs each target
  with its element when both sides have the same length and no star. A field that holds several bundles holds the
  fields of each, and a bundle held by a bundle is opened too. A base class's
  declaration is used only along single inheritance in which every base is a
  class of the same module: where any class of the chain has two or more bases,
  or a base the module does not define, nothing is taken from a base. A name a
  lower class binds in any way (a `def`, a property, an assignment, a slot)
  hides the base's declaration.
  `self.F.x` is a use of the one field `F.x`, and so is `b.x` where the method
  binds `b` once, by `b = self.F`. Any other `self.F`, or any other read of
  `b`, uses every field of the bundle. A write through the bundle
  (`self.F.x = 1`, `self.F.x.append(v)`, or `b.x = 1` where `b = self.F`) is a
  write of state for the stateless exemptions too, private or public as the
  bundle field `x` is named, whatever `F` is named. For these forms the score is
  the same whether the fields sit on the class or in the bundle. A bundle
  that reaches the field another way (a parameter or factory without an
  annotation, `setattr`, a starred assignment) is not read, and the field scores as one name.
- A call `self.X(...)` is a use of field X only when the class stores X:
  X is assigned on the instance in some method, or the class body, read in order, leaves
  X bound to data by a top-level `X = ...` or `X: T = ...` statement or names
  it in its last `__slots__` binding (a string, a sequence or a dict,
  annotated or not); a later binding replaces an earlier one and `del`
  unbinds. A bare annotation, `X: T` in the body or `self.X: T` in a method,
  binds nothing by itself. A class-body binding of a
  method is not data: `X = run` where `run` is a `def` of the class or an
  alias of one, `X = Base.run` where `Base` is a base class named in the class
  statement, a call that takes a method of the class as an argument
  (`singledispatchmethod(run)`, `abstractmethod(run)`, or a decorator factory
  such as `lru_cache(maxsize=None)(run)`), or `X = staticmethod(...)`,
  `classmethod(...)`, `property(...)`, `cached_property(...)` or
  `partialmethod(...)`. `functools.partial(run, ...)` builds a plain callable,
  so it is data, as is any other class-body value (`factory = dict`). So a field
  holding an injected callable (`self._run(...)` after `__new__` stored
  `self._run = run`) counts. Any other call, to a method defined on the class
  (plain, static, class or property) or inherited from a base, is dispatch,
  not shared state, and is left out.
- A method also uses the fields of every method of the same class it
  reaches through `self.X`, by a call or a property read, however many calls
  deep. A public method that names no field and works through private helpers
  uses the helpers' fields. Inherited methods are not followed. A read of a
  property reaches its getter, a store its `@X.setter` and a `del` its
  `@X.deleter`, each on its own; `self.X += 1` reaches the getter and the
  setter. When a name is defined twice, the last definition is the one
  reached. A static or class method is not followed: a field it names belongs
  to an object it builds. An access on anything but the instance reaches
  nothing. A bound method named without a call
  (`callback=self._run`) reaches `_run`: it runs later on the same instance.
  A class-body alias of a method (`execute = run`) is not followed, so
  `self.execute()` reaches nothing, as before.
- Two methods are joined only by a field both use, directly or through such
  calls. Calling the same helper joins two methods only when the helper uses
  a field.

For example, a class whose `__new__` stores `self._run` and `self._persist`
and whose `run` calls `self._persist(self._run(arg))` scores 0: both methods
use `_run`. A class whose `reads_a` uses `self.a` and calls `self.helper()`,
and whose `reads_b` uses `self.b` and calls `self.helper()`, scores 1.0 over
its three methods: no pair shares a field, because `helper` uses none. A
class whose `total` returns `self._left() + self._right()`, where `_left`
reads `self._a` and `_right` reads `self._b`, scores 0.333 over its three
methods: only `_left` and `_right` share nothing. A class whose `h1` writes
`self._a` and whose `h2` writes `self._b`, each then calling a `_step` that
calls both, scores 0: every method reaches both fields. Methods that always
run together use the same data.

The design check's `split-cohesion` rule counts cohesion differently, as LCOM4
(the number of connected groups of methods; [Advisory Design Check](DESIGN.md#advisory-design-check)). The
two measures differ on purpose: coupling LCOM asks whether methods share
data, LCOM4 asks whether the class splits into unconnected pieces, and a
method that calls another is connected to it. To predict both numbers for one
class:

| | Coupling LCOM | LCOM4 (`split-cohesion`) |
| --- | --- | --- |
| Result | share of disjoint method pairs, 0 to 1 | count of connected groups, 1 or more |
| Methods left out | static and class methods | static and class methods, properties, setters and deleters, `__init__`, `__new__`, `__post_init__` |
| Too few methods | under 2: no score | under 3: 1 |
| Body scanned | the body, nested functions and lambdas included | the body without nested functions, classes or lambdas |
| `self.m()` where `m` is a method, here or inherited | a method of this class: the caller also uses the fields `m` uses; an inherited one: joins nothing | a method of this class: joins the caller and `m`, when `m` is counted; an inherited one: a use of field `m`, so callers of the same inherited method are joined |
| `self.f()` where the class stores `f` | a use of field `f` | a use of field `f`; a property `p` called as `self.p()` is also a field |
| Shared field | joins the pair | joins the pair |

So the `helper` example above scores coupling LCOM 1.0 but LCOM4 1: both
methods call `helper`, which links all three into one group. Fields also
join methods in a chain under LCOM4 but not under LCOM: if `a` and `b` share
one field and `b` and `c` another, LCOM4 is 1 while the pair (`a`, `c`)
still adds to LCOM.

Only top-level classes are considered. Bare/subscripted bare `Protocol`,
`TypedDict` and `BaseModel` bases are exempt, as are stateless value shapes
described in [Configuring a Repo](CONFIGURING.md#coupling-settings). An enum whose
body names no attribute of `self` is exempt too: a class with a base named
`Enum`, `StrEnum`, `IntEnum`, `Flag`, `IntFlag` or `ReprEnum`, dotted or not.
Its members are its values, and a method that looks one up by `self`
(`_LABEL[self]`) uses no field. One `self.x` anywhere in the body, `self.value`
and a method call included, and the enum is scored like any class. Imports inside functions, classes or conditional
blocks, external dependencies, dynamic imports and runtime calls are not
coupling edges. Public-name fallback ignores imports and annotated assignments.

Suppressions has no fixed numeric cap: the allowed total is the live base-tree
total, plus active audited waivers. Categories are `noqa`, `type_ignore`,
`pylint_disable`, `pyright_ignore`, `file_level` and `per_file_ignores`.
Inline markers count once per matching category per code-line comment, not per
rule code; strings containing markers do not count. File-level directives
(ruff/flake8 noqa, mypy ignore-errors, pyright basic or report-setting false,
pylint skip-file), own-line pylint disable, and pre-code type-ignore directives
are counted separately. A tokenization failure deliberately over-counts
marker-bearing lines rather than returning zero. See
[`suppression/patterns.py`](../src/oo_ratchet/suppression/patterns.py).

`per_file_ignores` counts each listed code for each literal pattern, not each
matching file, in the ruff configs that can govern the scanned source. Ruff
applies to a file the closest config in its directory or above:

| Read | Rule |
|------|------|
| Files | A `pyproject.toml`, `ruff.toml` or `.ruff.toml` that git lists, when it is in a directory above a scanned source root (the repository root included) or anywhere inside one. With several roots, any of them |
| `extend` targets | Every listed file a counted config reaches through `extend`, wherever it is, once |
| Not read | Any other config, such as one in `spikes/x/` when the source is `src/pkg`: its ignores do not count and it cannot fail the gate |
| Listed | In the work tree: tracked, or untracked and not ignored; the root `pyproject.toml` is read from disk whenever it is there, ignored or not; a file a sparse checkout leaves out is read from the index. At the base: tracked at that commit. Submodules and nested repositories are not listed. A directory that is not a repository root is walked, without virtual environments |
| `extend` | `$VAR`, `${VAR}`, `${VAR:-default}` and a leading `~` are expanded as ruff expands them. Symlinks are followed when git lists them |
| `pyproject.toml` tables | `per-file-ignores` and `extend-per-file-ignores`, under `[tool.ruff.lint]` or directly under `[tool.ruff]` |
| Other config tables | The same two, under `[lint]` or at the top level |
| Names in reports | The pattern alone for the root `pyproject.toml`; `config:pattern` elsewhere, such as `pkg/ruff.toml:tests/*` |

Every config above the source counts, not only the closest, so that adding a
nearer one does not change what the base counts. Two names that are links to one
file each count, since each governs its own directory. The total can be higher
than what ruff uses, never lower. `check` reads the base
commit's configs from git's objects by the same rule.

A leading byte-order mark is skipped. The gate fails when a counted config cannot
be read, when one has an ignore table or an `extend` of the wrong shape, and when
the root `pyproject.toml`, `ruff.toml` or `.ruff.toml` does not parse. In the
work tree it also fails, naming both files, when an `extend` leads to no listed
file: one that is missing, ignored, outside the repository, or named with a
variable that cannot be expanded. Ruff reads some files that this parser
refuses, such as a TOML 1.1 table written over several lines. So a config below the root that does not parse counts 0, with
a warning naming it, only when its text holds neither `per-file-ignores` nor
`extend`, as in a project template. With either word it fails the gate. See
[`suppression/listing.py`](../src/oo_ratchet/suppression/listing.py).

## Updating and Making Exceptions

Run from the repository root, using the scored file's repository-relative path
for `relax --file`. Commit baseline and audit changes with the source change.

```bash
oo-ratchet oo update src/pkg/ --source PL-123
oo-ratchet oo relax src/pkg/ --file src/pkg/model.py --justify "Required API change" --source PL-123
oo-ratchet oo rebaseline src/pkg/ --file src/pkg/model.py --reason "Required API change" --source PL-123
oo-ratchet oo check src/pkg/ --base-ref "$(git merge-base origin/main HEAD)" --require-base
```

Each command runs one verb. The write contracts, implemented in
[`core/application/update.py`](../src/oo_ratchet/core/application/update.py),
[`core/application/reconcile.py`](../src/oo_ratchet/core/application/reconcile.py) and
[`core/application/waive.py`](../src/oo_ratchet/core/application/waive.py), are:

| Verb | Allowed / refused |
|------|-------------------|
| `update` | Scopes to the base diff, carries rename history, removes vanished rows, writes new/non-regressing rows; refuses any metric regression against the baseline at the merge base (the in-tree baseline when the base has none) and preserves refused rows. The binding commits are the base commit, the tip of `origin/main` (also with `--base-ref`, so that a squash merge of `origin/main` is covered) and every commit being merged. A file the branch added is one that no binding commit has, under its name or the one it was renamed from, and that no baseline committed at a binding commit or at HEAD has a row for (keys are compared as normalized paths, so `./pkg/a.py` is `pkg/a.py`): `update` writes its current scores and refuses nothing for it, whatever uncommitted row an earlier run wrote, and `check` judges it. One limit: once the row of a new file is committed on the branch, `update` compares with it again, because a stale base cannot be told apart from a branch-added file with a committed row. No file counts as added when one of those baselines is absent or empty (`{}`). Not covered: a cherry-pick or rebase stopped on a conflict, `git stash apply`, or `git merge --squash` of a branch that is not the base ref, that brings in a file from a commit that is not on the base ref. Such a file is new relative to the base, `check` judges it as new, and its row was never on the base ref. The tip rule binds the tip of `origin/main` only: with a mainline of another name and `--base-ref <merge-base sha>`, a squash merge of that mainline is not bound. Naming the mainline ref itself as `--base-ref` binds it, and `check` against that ref reports the regression. These baselines are read only when a file would otherwise be refused, so an unreadable one stops only such a run, naming the commit and path; an unborn HEAD has no baseline. `update` in `oo` reads the base baseline it compares with on every run. `coupling update` compares any other file with the in-tree row. When that row is gone and the base commit has the file, as after a delete that `update` recorded, the merge-base row is compared instead. For a file of the base commit with no base row, its scores at that commit are the merge-base row. A later commit on a branch may give back part of an earlier commit's gain while it stays no worse than the base. A module anywhere in the scan that does not parse stops it before anything is written (exit 2). |
| `reconcile` | Explicit whole-scored-tree never-loosening sweep, with rename carry and deletion pruning; not a reset. It sweeps the source it is given: the row of a baselined file outside that source is kept as it is and counted in the report (`N row(s) outside this source kept`), whether or not the file is on disk, so a file renamed in another package keeps its row for that package's own run. It refuses a metric worse than the in-tree row (the merge-base row when the in-tree one is gone and the base commit has the file), except for a file the branch added, as `update` defines it: no binding commit has it and no committed row binds it. `coupling` has no `reconcile`. Refuses (exit 2, nothing written) when a module anywhere in the scan does not parse. |
| `relax --file FILE --justify TEXT` | Writes all current metrics for an already-baselined scored file, even over target. A file of the base commit with no row counts as baselined: it is compared with its base row or base scores. Refuses blank justification, unscored files, new files, or a file with no actual regression. Audits only loosened metrics as waiver deltas. |
| `rebaseline --file PATH [--file PATH...] --reason TEXT` | Bounded bless of only the named scored files; refuses a blank reason (exit 2) or a blank `--file` (exit 2, `a blank path names no file`). A metric blocks its file only if both outside target and worse than its prior baseline. Unchanged/improved over-target debt carries; without a prior metric, outside target refuses. Accepted files are written even if others refuse (exit 1). A refusal for a score over its target names the two verbs that record it: `relax --file` for a score worse than the recorded one, and `rebaseline --reason TEXT` without `--file` for a metric the recorded row lacks, as after an upgrade that adds a metric. |
| `rebaseline --reason TEXT` | Reset of the rows of the source tree to the parse-clean current snapshot. Can loosen; audited with the reason and every changed metric, but unlike relax/bless does not itself grant a check-time regression waiver. `--reason` is a required option, and a blank one is refused before anything runs (exit 2, `oo-ratchet <gate> rebaseline: error: rebaseline requires a non-blank --reason TEXT` on stderr). The row of a baselined file outside the source is kept as it is, whether or not the file is on disk, and the report counts those rows (`N row(s) outside this source kept`), so a repository whose baseline holds several packages resets each with its own run. A source in which no file was scored resets nothing, and the report says `no file was scored in this source; no row was reset`. `coupling rebaseline` refuses a source that is part of a package (a directory or file with a directory above it, inside the repository, that holds an `__init__.py`; exit 2, `this source is part of a package`, nothing written), because an import count and an import circle are scores of a module in its whole package; `oo rebaseline` takes such a source and resets only its rows. Stops (exit 2, `incomplete scan`, nothing written) when a module anywhere in the scan does not parse. Rows of files inside the source that are deleted from disk are dropped, counted in the report (`rows removed: N`) and listed under `removed` in the audit line, as is a row keyed outside the repository (an absolute or `../` key) and a second spelling of a scored file (`./pkg/a.py`). |

A write treats a baselined file inside its source as deleted, and drops its
row, only when the file's exact name is missing from its directory (or the directory is
missing). Any other error asking about the file (a directory it cannot
read, an I/O fault) fails the gate as unreadable state, writing nothing, so a
write never drops a row it could not check; a file renamed only in case is
deleted under its old name.

Rows for files outside the gated source (for example after the gated source is
narrowed in `[tool.oo-ratchet]`, or the rows of another package that shares
the baseline) are kept: `rebaseline` and `reconcile` write the rows of their
source and leave these as they are, and `check` ignores them, because it
compares only the scored files a change touches.

All OO writes refuse when `GITHUB_ACTIONS=true` unless `--allow-ci-write` is
passed. Every write of a baseline or ledger (OO, coupling and suppressions:
`update`, `reconcile`, `rebaseline`, `rebaseline --file`, `relax`)
saves the file first and then appends its audit line. The file is replaced
whole (a temporary file, synced, then renamed over it, keeping its mode), so
a failed save leaves it byte-identical and appends nothing. If the audit line
cannot be written, the log is cut back to its previous length and the
previous file is restored (a first one is removed), and the command fails. A
state file or directory that cannot be written fails the gate as unreadable
state (`cannot write <file>`), exit 1, with no traceback. Scoped update refuses an unresolved base when a baseline exists (or
`--require-base` is set); only first adoption without an in-tree baseline may
bootstrap the whole scored tree. Reconcile also needs a resolvable default base
when a baseline exists, to preserve rename provenance. `--source` is optional
audit metadata (for example a PR/bead reference), not authorization;
`--justify` belongs to `relax` and `--reason` to `rebaseline`, both the bounded bless (`--file`) and the reset.
`--reason`, `--justify` and `--source` refuse an option as their text, before
anything is written (exit 2, `<value> is an option, not its text: the text may
not start with -- or be short flags such as -v`): any word that starts with
`--`, or a `-` followed only by letters (`-v`, `-hv`). An unquoted, empty
`$REASON` would otherwise make the next flag the audited text and drop it from
the run; quoting cannot tell the two apart, so such text is refused in every
spelling.
`coupling relax --base-ref REF` writes nothing and exits 1
(`FAIL: cannot resolve --base-ref REF`) when `REF` does not resolve.

`oo check` requires touched-file baseline values to equal current scores.
It compares those scores against the baseline committed at the merge base,
never against an intermediate commit on the branch, follows renames, rejects
regressions, and normally requires at least one improvement across existing
touched files.

`check`, `update`, `reconcile`, `relax` and `rebaseline --file`, in both gates,
judge a file with no row in the base baseline by one rule. It is compared with
its scores at the base commit only when a valid scan of the source selection at
that commit yields a score for it. Otherwise it is new: `oo` judges it by the
targets, `coupling` reports `NEW` `INFO`. The base commit's selection is the one
its own settings name, or the same paths there when the command line named the
source. A rename never widens it. So a module is new when it was added later,
moved in from outside the selection, renamed from a file that is not `.py`, or
was a symlink, a directory or unreadable or unparseable code there, or code
too deeply nested for Python to build its syntax tree. Such a file does not
stop the scoring of the others. Every file
is new when the base selection is not valid, for example with no module or with
a duplicate module, a root that resolves outside the base commit's checkout,
or base settings that declare only `roots` or only `namespace`; the run then writes one warning on stderr, `no scores from
the base commit <sha>: <reason>; files without a base row are judged as new`.
Only a failing git command stops the run (exit 1), naming the file and the
commit.

The base row covers a row that was never written and a `{}` baseline without
`--require-base`. Base baseline keys are matched as normalized paths, so a
`./pkg/a.py` row is the row of `pkg/a.py`, and an exact key wins. The base is
what the change is measured against, so a file added after the base commit is
new even when a later commit on `origin/main` has it.

A gated metric missing from a file's base row, as in a baseline
an older version wrote, is compared with the score of the file as it was at the
merge base: unmoved it is neither a regression nor an improvement, worse it is
a regression, better it is an improvement. `update`, `reconcile`, `relax`,
`rebaseline --file` and `coupling` do the same. A renamed file is scored under
its old name, inside the selected source or not. A file the base tree does not
have keeps the row as written, the missing metric is judged by its target, and
the report says `not in the base tree`. When the file whose row needs the
metric cannot be read or parsed there, the run stops with exit 2; another
file's problem does not stop it. With no base commit, `relax` and
`rebaseline --file` refuse such a row. Scoring the base takes a detached
checkout in a temporary directory, which runs the `post-checkout` hook. If all files are new, passing
their targets suffices. If every touched file already in the base meets all
eight targets and nothing regressed, the requirement
is met, because at target no metric can improve further, and the gate prints `PASS: all touched files at target, no
regressions`. One touched file off target on any metric restores the
requirement: some existing file must improve. With no touched scored Python files, `check`
passes once every row the branch rewrote matches the code: a file improved
and then reverted to its base contents leaves its row out of date until
`update` refreshes it.
`--allow-no-improvement` waives only the improvement requirement, not
regressions or baseline integrity; a module that does not parse stops every
action (see [Incomplete Scans](#incomplete-scans)).

Relax/bless audit entries absent from the comparison base waive only their
recorded file/metric pairs, and only while the current value is locked in the
in-tree baseline; an exercised waiver also satisfies must-improve. Historical
entries already at the base do not waive later regressions. A full reset is
therefore not a substitute for relax when a change needs a waiver.

Both OO and coupling scoped `update` also **backfill missing rows**
for parse-clean scored files outside the diff, including untracked files in
the scored tree. Existing untouched rows are not refreshed. Rename targets
use the normal carry path, not backfill. Backfills appear as `backfilled` audit
paths, not metric deltas or improvements; successful runs print them. Updates
may still write accepted rows/backfills when another file refuses; they return
nonzero and suppress the success-only backfill output. See
[`tests/test_update_backfill.py`](../tests/test_update_backfill.py).

Both scoped `update` runs also drop the baseline row of any file that no
longer exists in the tree, whether or not the diff names it, and report it under
`removed` (in the printed summary and the audit entry). A rename source keeps its
row until the rename target is written.

Coupling is regression-only (no must-improve condition) and supports its own
relax/bless flow. Its `rebaseline` has the OO contract: a non-blank
`--reason` is required, a source that leaves out a baselined file still on
disk refuses with exit 2, and the audit line carries the reason and every
changed metric.

`suppressions update` judges the counts as `suppressions check` does: against a
fresh scan of the base tree (the merge base of `origin/main` and `HEAD`, or
`--base-ref`), with the same waivers, whether or not a baseline file exists. It
writes any total `check` accepts, also one above the total in the baseline file;
the written total may exceed the base total by the waived count. A total `check`
fails is refused with `check`'s report, and nothing is written. A git error, or
a base that does not resolve while a baseline file exists, also writes nothing.

Some runs pass with nothing compared: no base and no baseline file, or a base
without the source tree. `update` then writes the first baseline, or a total no higher
than the file's, and prints why nothing was compared. It refuses a higher
total, which only `rebaseline` records.
`--require-base` still needs a base that resolves.
`suppressions rebaseline --reason TEXT` is the one write that may record a total
`check` fails against the same base; it does not waive the live base-tree
increase. `suppressions relax --file FILE --justify TEXT` records a per-file
ceiling in `.punt-labs/oo-ratchet/suppression-relax.json`; only the current change can use it, and
growth beyond the ceiling is not covered.

## Baseline and Audit Formats

Files live in `.punt-labs/oo-ratchet/` under the repository root, never in the
project root. A run moves a legacy root file (`.oo-baseline.json`,
`.oo-coupling-baseline.json`, `.suppression-relax.json` and the rest, each
without its dot-prefix in the new name) into the directory by itself. It stops,
naming both paths and moving nothing, when a file exists in both places. A
check also reads a base commit that still holds the legacy files.
`.punt-labs/oo-ratchet/oo-baseline.json` and
`.punt-labs/oo-ratchet/coupling-baseline.json` are JSON objects keyed by repository-relative POSIX
file path; each newly scored value has exactly the tracked
metric fields in its table above, stored as numbers. There is no version,
timestamp, cap or justification field in these two snapshots. OO scorer-only
`file`, `top_level_functions` and `top_level_statements` are not baseline fields.
For example, one complete row in each respective file:

```json
{
  "src/pkg/model.py": {
    "encapsulation_ratio": 1.0,
    "max_params": 1.0,
    "max_complexity": 1.0,
    "complexity_excess": 0.0,
    "module_size": 12.0,
    "init_violations": 0.0,
    "public_attr_violations": 0.0,
    "future_annotations": 1.0
  }
}
```

```json
{
  "src/pkg/model.py": {
    "efferent_coupling": 1.0,
    "public_names": 1.0,
    "circular_imports": 0.0,
    "max_lcom": 0.0,
    "avg_lcom": 0.0
  }
}
```

`.punt-labs/oo-ratchet/oo-audit.jsonl` and `.punt-labs/oo-ratchet/coupling-audit.jsonl` append one JSON object per
write. Their fields are:

| Field | Meaning |
|-------|---------|
| `ts` | UTC timestamp, `YYYY-MM-DDTHH:MM:SSZ` |
| `commit` | Short HEAD SHA, or null when unavailable |
| `source` | Optional caller reference, otherwise null |
| `files_scored` | Number of parse-clean files scored |
| `files_improved` | Writer's improvement count. OO updates count files with a metric strictly better than their previous row (not new rows, backfills, or a move of a ceiling metric (`module_size`, `max_params`, `complexity_excess`, `max_complexity`) that stays under its target); coupling updates count new rows and rows with a metric strictly better than before, not backfills and not a row whose only change is a ceiling metric (`efferent_coupling`, `max_lcom`, `avg_lcom`) moving at or under its limit |
| `files_regressed` | Writer's refused/regressed file count; not necessarily zero for an intentional bless |
| `verdict` | Operation/result: `pass`, `fail`, `relaxed`, `rebaseline-files` (written by `rebaseline --file`), `rebaseline` |
| `reason` | Human justification; always present for `relaxed`, `rebaseline-files`, and `rebaseline` (audit files written before 0.11 may hold a first `rebaseline` with it absent for OO, null for coupling); otherwise OO omits it and coupling writes null |
| `deltas` | Path -> metric -> `[old, new]`; ordinary update changes, every changed metric for `rebaseline`, but only waived regressions for relax/bless. For `rebaseline`, a file with no previous row records each metric's before as `0.0`, and a metric the scorer no longer emits records its after as `0.0` |
| `removed` | Deleted baseline paths; always present for OO, omitted when empty for coupling |
| `improved` | Optional bless-only path/metric deltas for gains, separate from waivers |
| `within_limit` | Optional coupling bless-only path/metric deltas that are neither: a ceiling metric (`efferent_coupling`, `max_lcom`, `avg_lcom`) moving under its limit, or a metric the row lacked (counted from `0.0`) within its limit |
| `backfilled` | Optional list of missing out-of-diff paths added, without implying improvement |

Example OO relax audit line (illustrative values):

```json
{"ts":"2026-01-01T00:00:00Z","commit":"abc1234","source":"PL-123","files_scored":4,"files_improved":0,"files_regressed":1,"verdict":"relaxed","reason":"Required API change","deltas":{"src/pkg/model.py":{"max_complexity":[12.0,14.0]}},"removed":[]}
```

Example OO rebaseline audit line (illustrative values):

```json
{"ts":"2026-01-01T00:00:00Z","commit":"abc1234","source":"PL-123","files_scored":4,"files_improved":1,"files_regressed":1,"verdict":"rebaseline","reason":"Adopt the new scorer","deltas":{"src/pkg/model.py":{"max_complexity":[12.0,14.0]},"src/pkg/view.py":{"max_params":[7.0,6.0]}},"removed":["src/pkg/old.py"]}
```

`.punt-labs/oo-ratchet/suppression-baseline.json` has `total` (sum of categories), `by_category`
(all six category totals), `by_file` (only nonzero categories per source path
or literal per-file-ignore pattern), and `updated_at` (UTC timestamp).
Unlike OO/coupling snapshots, it is not the comparison source for `check`:
both current and base source are scanned with the current counter.

```json
{
  "total": 1,
  "by_category": {"noqa": 1, "type_ignore": 0, "pylint_disable": 0, "pyright_ignore": 0, "file_level": 0, "per_file_ignores": 0},
  "by_file": {"src/pkg/model.py": {"noqa": 1}},
  "updated_at": "2026-01-01T00:00:00Z"
}
```

`.punt-labs/oo-ratchet/suppression-audit.jsonl` uses different records: plain updates contain `ts`,
`total`, `by_category`; relax records contain `ts`, `verdict: "relaxed"`, `file`,
`before`, `after` (file counts), `reason`, `commit`; resets contain `ts`,
`verdict: "rebaseline"`, `before` (old total or null), `total`, `by_category`,
`reason`, `source`, `commit`. Example plain update:

```json
{"ts":"2026-01-01T00:00:00Z","total":0,"by_category":{"noqa":0,"type_ignore":0,"pylint_disable":0,"pyright_ignore":0,"file_level":0,"per_file_ignores":0}}
```

`.punt-labs/oo-ratchet/suppression-relax.json` is a JSON array of entries with `file` (path),
`ceiling` (positive integer allowed file total), `justify` (human explanation)
and `added_at` (UTC timestamp). Re-relaxing a file replaces its entry:

```json
[{"file":"src/pkg/model.py","ceiling":2,"justify":"Upstream typing gap","added_at":"2026-01-01T00:00:00Z"}]
```

## Namespace Workspaces

All gates accept portions of one top-level namespace as a single scan:

```bash
oo-ratchet coupling check --namespace punt_lux \
  packages/lux-kernel/src/punt_lux packages/lux-hub/src/punt_lux
oo-ratchet design diff --namespace punt_lux \
  packages/lux-kernel/src/punt_lux packages/lux-hub/src/punt_lux \
  --base-ref origin/main
```

Each root is the namespace directory itself, not its parent `src` directory
or a component such as `punt_lux/kernel`. A root `__init__.py` is not required.
Portions are joined before resolving imports or measuring cycles and package
metrics; they are not independent scans. Duplicate module definitions across
portions, nonexistent roots, unmatched globs and entirely empty selections fail
before any baseline is written. Repeated identical roots are deduplicated.

Alternatively, configure the selection in the working directory's nearest
`pyproject.toml` (searched up to the root of the repository or linked worktree;
a submodule reads the project above it) and omit positional sources:

```toml
[tool.oo-ratchet]
namespace = "punt_lux"
roots = ["packages/*/src/punt_lux"]
```

Configured paths and globs are relative to that file. Explicit roots override
configured roots; specify `--namespace` with an explicit single root to opt in.
A single positional source without `--namespace` retains legacy behavior.
The namespace must be one top-level Python identifier.

With no positional source, no `--namespace`, and neither `roots` nor
`namespace` in `[tool.oo-ratchet]`, every gate (and `goal show`, `goal summary`,
`goal propose`) looks under `src/` beside the nearest `pyproject.toml` and names
the package it scans on stderr. It takes the package named like the `[project]`
name (ignoring case, with `-`, `_` and `.` alike), or the only code under `src/` when that is a
package. It exits 2 and says what to pass when there is no package, when other
code makes the choice ambiguous, when the code named like the project has no
`__init__.py`, or when the package links outside the project or is its own
checkout.

Import identity is the namespace plus the source-relative dotted key, e.g.
`punt_lux.kernel.paths`. Internal coupling keys and design module keys retain
the legacy namespace-relative spelling (`kernel.paths`); layer edges retain
fully qualified names. Existing module-name declarations therefore need **no
rekey**. Physical-path configuration (coupling caps, suppression waivers),
baselines and audit rows retain actual repository-relative file paths. Moving
a file changes its physical key; `--base-ref` uses Git rename
detection to pair its old and new keys, including the base-commit scans of
the design and suppression checks. List all portions of the namespace when moving a monolith
into a workspace so its before/after graph scopes are equivalent.

Historical root globs are constrained to the selected namespace name and retain
resolved physical portions. Relative symlink portions within the checkout are
deduplicated; links escaping a historical checkout fail closed. Use physical
roots rather than absolute symlinks for portable history checks. Historical
scans retain both the selected project's configuration and repository-root Ruff
ignores.

The usual `check` and `update` verbs and their `--base-ref` and `--require-base` options apply
to the baseline gates; `design diff` and `design check` take `--base-ref REF`.
A module git reports as renamed keeps its design findings under the new name
([Design Check Reference](DESIGN.md)).

### Sparse Checkouts

A sparse checkout does not change what a gate measures. A source file it leaves
off the disk (a skip-worktree index entry) is read from the index, by every
gate, along with a namespace root that is left out whole and that a `roots`
pattern matches. A file that is on disk is read from disk, edits included.
A source directory left out whole is measured too, whether it is named on the
command line, matched by a `roots` pattern or found when no source is named.
The base commit is checked out without the checkout's sparse patterns.
An index whose header is not one git writes stops the scan with exit 2.

## Paths Outside the Repository

A gate judges and records only its own repository. `oo`, `coupling` and
`suppressions` take the repository of the working directory (the working
directory itself when it is in none: everything below it is then inside,
checkouts included); `layers` takes the repository that holds
its source. `check`, `update`, `reconcile`, `rebaseline` (with or without
`--file`), `relax` and `oo audit` stop with exit 2,
before anything is judged or written, and name each path that is outside:

- a source directory, file or namespace portion;
- a module inside the source that is a symbolic link to a file outside;
- anything in a repository nested inside this one (another repository, a
  submodule, a linked worktree), whether named itself or found in the source:
  git reports none of its changes here. Run the gate from inside it instead;
- a file named by `--file` to `relax` or `rebaseline`. One such name refuses the
  whole command, including the other files it lists. A relative name is read
  from the repository root and the working directory: a reading that is on
  disk decides, and a name on disk under neither must be inside under both.

A source inside the repository must be spelled as it is on disk. A file system
that ignores letter case opens `src/PKG` for `src/pkg`, but its keys would match
nothing git reports, so the same actions refuse it with exit 2.

Paths are judged after symbolic links are followed; a path the file system
will not answer for (a permission error, a link loop) stops the run as an
incomplete scan, exit 2. `..` spellings, a subdirectory of the repository,
links that stay inside it, and runs from inside a submodule, a nested
repository or a linked worktree (each judged as its own repository) work as
usual. The views (`show`, `show --per-file`,
`log`, `layers suggest`, each with or without `--json`) write no baseline or
audit entry and are not held to the repository. Every `oo`, `coupling` and
`suppressions` verb, views included, and `layers check` and `layers update`
open the gate's state, which moves a legacy root state file into
`.punt-labs/oo-ratchet/`; `layers show` and `layers suggest` do not open
state, so they leave such a file in place. `layers show` needs its source inside a git
repository.

A baseline that holds a row for an outside file (an absolute or `../` key,
written by an earlier version) fails `oo check` and `coupling check` with
exit 1, naming the rows. It is repaired by `update --base-ref REF` or
`rebaseline --reason TEXT` on a source inside the repository: either drops
the row. A row keyed by an in-repository symbolic link leading outside is
dropped the same way once the link is removed. The audit log keeps its
history.

## Incomplete Scans

A gate that cannot see all of its input stops with exit 2 and names the cause.
It never passes over the part it could read, and it never reports a plain
`FAIL`, which would read as a measured regression. The one exception is the
advisory `design list`: a module that does not parse is
listed as skipped and the run exits 0 (below).

- **A module that does not parse.** The `oo` and `coupling` views (`show`,
  `show --per-file`, `--json`) exit 2. The table views end with one line per such
  module, `ERROR: pkg/bad.py could not be parsed: invalid syntax (bad.py, line
  1)`; the JSON keeps the module's `{"file", "error"}` row. Every ratchet
  verb (`check`, `update`, `reconcile`, `rebaseline`, `relax`,
  and `oo audit`) stops before any
  verdict or write with `incomplete scan: pkg/bad.py could not be parsed`,
  whether or not the diff touches the module; the completeness audit cannot
  tell whether a module it could not score is in the baseline. A single-file
  source (`oo show pkg/bad.py`) behaves the same as a directory: the views exit 2
  with the `ERROR:` line and the ratchet verbs with `incomplete scan:`. `layers`
  stops with the same message. `design list` is advisory and keeps such a module in its
  `skipped (unparseable)` list (the `skipped` array in `--json`) and exits 0;
  `design diff` and `design check` exit 2 with `oo-ratchet design diff: error:
  unreadable or unparseable Python: pkg/bad.py`.
- **A module too deeply nested for Python to build its syntax tree** (a sum of
  tens of thousands of terms, say) is, to every command, a module that does not
  parse: the same verdict and the same exit status as above. The `oo` and
  `coupling` views print
  `ERROR: pkg/bad.py could not be parsed: too deeply nested for Python to build
  its syntax tree (bad.py)`. How deep Python builds differs between builds and
  with the stack size. A module that parses but is nested too deeply for a
  gate to walk stops the run with an error, in every gate. One exception:
  where `design` cannot build the symbol table of a function, it says nothing
  of where that function belongs, warns, and goes on.
- **A directory the scan cannot list.** Every gate, `goal` included, stops
  before scoring with exit 2 and `oo-ratchet <noun> <verb>: error: incomplete
  scan: cannot read pkg/locked: Permission denied` on stderr. A configured root pattern (`roots =
  ["parts/*/ns"]`) that must list a directory it cannot read, such as
  `parts/b`, stops the gate the same way instead of dropping that portion.
- **A module the scan cannot read** (no read permission, not UTF-8, a
  package `__init__.py` coupling reads for its package metrics). Every gate,
  `design` included, stops with `incomplete scan: cannot read pkg/a.py:
  Permission denied` or `cannot read pkg/a.py: not UTF-8 (<reason>)`, a
  different message from a module that does not parse. `suppressions` honors a
  PEP 263 coding cookie and reads a module without one as UTF-8.
- **A source the gate cannot tell is there.** On Python 3.14 a source path
  under a directory the user cannot search (for example `outer/` at mode 600)
  stats with "Permission denied". `oo`, `coupling`, `suppressions`, `layers`
  and `goal` stop with `incomplete scan: cannot tell whether outer/pkg exists:
  Permission denied`, not `Not found: outer/pkg`.
- **A checkout git refuses to open.** Only git's answer "not a git repository
  (or any of the parent directories)" means the source is outside a repository,
  a state the gates handle (the cwd stands in for the repository root). Any other
  refusal, such as "detected dubious ownership" or an unsupported repository
  format, stops the gate with
  `incomplete scan: git refused the repository at <dir>: <git's message>`.
  git runs in the C locale, so a translated git
  gives the same answers: a baseline missing at the base commit is still a
  first adoption.

The import name of a scanned package does not depend on the cwd: `oo-ratchet
coupling show .` run inside `pkg/`, `coupling show ../pkg` and `coupling show pkg` from its
parent all resolve `from pkg.a import x` and report the same coupling and
cycles.

## Diagnostics and Usage Telemetry

Gate reports and `--json` output go to stdout only. Diagnostics and usage
capture are two separate pipelines with separate files, both written through
the shared [`punt-observe`](https://pypi.org/project/punt-observe/) package.

### Diagnostic log

Each run appends to `~/.punt-labs/oo-ratchet/logs/oo-ratchet.log`, one line per
record: `2026-11-27 22:28:00 [INFO] oo_ratchet.usage: Finished oo gate: pass in 7 ms`.

- **Location and permissions.** The directory is `0700`; the log, its backups
  `oo-ratchet.log.1` to `.5` and the rotation lock file are `0600`. Existing
  loose files are tightened at startup. If one cannot be (a backup slot that is
  a symlink, for example), the run stops with exit 2 and
  `cannot open the diagnostic log`, and writes nothing.
- **Rotation.** 5 MiB per file, 5 backups, safe for several oo-ratchet
  processes writing at once (a lock file serializes the rollover). Total
  storage stays under 30 MiB.
- **Redaction.** Every record is redacted after formatting, including
  exception text and tracebacks: URL credentials, paths and query strings are
  masked, control characters are escaped, and a record is one physical line.
  The home directory prefix of a path becomes `~`. The rest of a path is kept
  as written, so a repository's directory names appear in the lines that name
  a baseline or audit file.
- **Levels.** INFO records a decision or a state change, and the redacted
  traceback of an unexpected exception. WARNING records a refusal the caller
  must act on or state that could not be read. ERROR records a run that ended
  in an unexpected exception. Warnings and errors are also echoed to stderr;
  with `-v` INFO is too, the traceback included.
- **What a run logs.**
  - Start: `Configured cli diagnostics (pid=<n>)`, then
    `Running <noun> (oo-ratchet <version>)`; end:
    `Finished <noun> gate: <outcome> in <n> ms`.
  - A write that changes state: `Wrote baseline <path>: <n> files`,
    `Wrote suppression baseline <path>: <n> total`,
    `Wrote layers baseline <path>: <n> edges`,
    `Appended <verdict> entry to audit <path>` (the verdict is `pass`,
    `rebaseline-files`, `relax` and so on). `update`, `rebaseline` (with or without
    `--file`), `reconcile` and `relax` all log through these.
    Counts and file names only: never a baseline row, a `--reason` or a
    `--justify` text.
  - A refusal or failed check: `Operation refused: <kind>, <kind> (<n>
    subjects)`. The kinds are the closed names the report uses, such as
    `regression`, `no-improvement`, `suppression-increase`, `base-unresolvable`
    (`--require-base` with no base), `base-ref-unresolvable` (`--require-base`
    and a `--base-ref` that does not resolve), `base-stale`, `base-ref-stale`
    and `ci-write`. A gate doing its job (a regression, a refused loosening)
    is INFO; a cause you can fix, such as an unresolvable base, is a WARNING.
    The subjects (file names) are counted, not listed.
  - Unreadable state: `Gate state unreadable for <gate> (<ErrorType>): '<message>'`, a
    WARNING, for a corrupt baseline, an unreadable audit log, a bad
    `pyproject.toml` or a failed git command.
  - An unexpected exception: `Finished <noun> gate: error in <n> ms` at
    ERROR, then `<noun> gate traceback` at INFO with the traceback. The run
    prints `oo-ratchet <noun> <verb>: error: failed unexpectedly: <Type>:
    <message>` on stderr (and `{"error": ...}` under `--json`) and exits 2. A
    failure before the run starts, such as a working directory that no longer
    exists, prints the same line and exits 2 without the `Finished` line.
  - Git degradation: a WARNING when git cannot run.
  - Nothing else: no per-file or per-iteration lines.

### Usage telemetry

Each run records one local event, `oo-ratchet.cli.<gate>` schema version 1, in
`~/.punt-labs/oo-ratchet/telemetry.db` (SQLite; when several runs start at once,
setting up the store can take up to 8 seconds; the directory is `0700`, the
database and its `-wal` and `-shm` files `0600`). The schema is an allowlist of
two typed attributes: `outcome` (`pass`, `fail`, `invalid` or `error`) and
`duration_ms`. An unknown attribute, a wrong type or an unknown version drops
the event; it never fails the run. No paths, source, baselines or report text
are recorded, no identifier is hashed (so no salt file is created), and nothing
leaves the machine: oo-ratchet imports no exporter, and network export is a
`punt-observe` setting that needs its own opt-in.

- **Retention.** 90 days by default. Expired rows are deleted and the space is
  reclaimed when the database is opened at the start of the next run.
  Retention is machine-scoped: the store is shared by every repository and
  events carry no project key, so no `pyproject.toml` setting changes it (a
  `telemetry-retention-days` key is ignored). Retention cannot be unlimited.
- **Off switches.** Any one of these turns capture off, and nothing is opened
  while off: no database, no sidecar files, no background thread. The diagnostic
  log is unaffected.

  | Switch | Scope |
  |--------|-------|
  | `PUNT_TELEMETRY=off` | every Punt Labs tool on the machine |
  | `OO_RATCHET_TELEMETRY=off` | oo-ratchet, from the environment |
  | `telemetry = false` under `[tool.oo-ratchet]` | one project |

  `off`, `0`, `false` and `no` all mean off in the environment variables. The
  `pyproject.toml` is the nearest one found from the current directory up to
  the root of the repository or linked worktree; a submodule reads the project
  above it. A `telemetry` value that is not `true` or `false`, or a
  `pyproject.toml` that cannot be parsed, turns capture off and logs a WARNING.

## What the Ratchet Measures and Does Not

The ratchet encourages decomposition and selected OO conventions, not proof of
good OO design. Module shape (classes per module, methods against functions)
is reported but not gated; encapsulation checks underscore-prefixed assignment targets, not access control
or behavioral boundaries. LCOM adds a real data-cohesion signal (shared fields
between instance methods), and internal-import counts/cycles expose structural
coupling. Size, parameter and complexity limits and suppression counts are
general Python maintainability signals, not specifically OO quality. There
are no checks of inheritance design, polymorphism, substitutability, domain
modeling or whether an abstraction has a coherent responsibility; small classes
and shared fields can still encode poor designs. Use the gates as review
prompts and regression protection, not a replacement for design review.

## Provenance

Seeded from vox (`tools/oo_ratchet`, `tools/coupling`, `tools/suppression`),
then merged:

- **quarry**: `coupling check --tripwire`, `tokenize`-based suppression scan, and an
  extraction waiver for the two class-shape ratios, since removed with those
  ratios.
- **lux**: the bounded bless (`rebaseline --file`) with over-cap carry (here `core/application/blessbase.py`),
  vanished-row cleanup on `update`, removed rows recorded in the audit log;
  in 0.2.0 the broad stateless-value LCOM exemption, exact-path coupling caps
  (as `[tool.oo-ratchet.coupling]` config) and the coupling bounded bless.
- **new here**: unreadable or non-UTF-8 files become error rows instead of
  crashing the OO scorer (PL-778).
