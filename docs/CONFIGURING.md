# Configuring a Repo

How to set up a Python repository to use `oo-ratchet`. The steps run in
order: install the tool, adopt the baseline gates, set options in
`pyproject.toml`, add layer rules, and wire everything into `make` and CI.
[A Strong Configuration](#a-strong-configuration) shows where the steps end up.

Every command here was run on a small scratch package, `shop`. Paths, hashes
and the merge-base SHA differ in your repo.

**Contents:**

- [Install](#install)
- [Enabling oo-ratchet in a Repository](#enabling-oo-ratchet-in-a-repository)
- [Choose Gates and Their Order](#choose-gates-and-their-order)
- [Adopt the Baseline Gates](#adopt-the-baseline-gates)
- [Settings in pyproject.toml](#settings-in-pyprojecttoml)
- [Adopting Clean Architecture with oo-ratchet](#adopting-clean-architecture-with-oo-ratchet)
- [Makefile Targets](#makefile-targets)
- [CI Workflow](#ci-workflow)
- [Where State Files Live](#where-state-files-live)
- [Upgrading](#upgrading)
- [Changing a Baseline Later](#changing-a-baseline-later)
- [A Strong Configuration](#a-strong-configuration)

## Install

`oo-ratchet` needs Python 3.13 or newer. Add it as a development dependency:

```bash
uv add --dev punt-oo-ratchet
```

Or install it with pip:

```bash
pip install punt-oo-ratchet
```

Or run it once without installing:

```bash
uvx --from punt-oo-ratchet oo-ratchet --help
```

The examples below use `uv run oo-ratchet`. Drop `uv run` if the command is on
your `PATH`.

Every command is a noun and a verb: `oo-ratchet <gate> <verb> [SRC]...`, for
example `oo-ratchet oo check src/shop/`. `oo-ratchet -h` lists the gates,
`oo-ratchet <gate> -h` lists a gate's verbs, and `oo-ratchet <gate> <verb> -h`
lists that verb's options. `--json`, `-v` (`--verbose`) and `-q` (`--quiet`)
go before the gate or after the verb. Exit 0 passes, 1 fails a check, 2 is a
usage or input error. A gate with no verb is a usage error:

```text
oo-ratchet: error: oo needs a command: show, check, update, reconcile, audit, rebaseline, relax, log
Run oo-ratchet -h, or the command with -h, for its usage.
```

## Enabling oo-ratchet in a Repository

A coding agent working in your repository does not know about the gates until
you tell it. To turn that on for everyone who clones, run this once, anywhere
inside the repository, and commit the files it names:

```bash
uv run oo-ratchet enable --scope project
```

It deposits a short agent guide at `.punt-labs/oo-ratchet/CLAUDE.md`, writes the
marker `.punt-labs/oo-ratchet/enabled` and adds
`@.punt-labs/oo-ratchet/CLAUDE.md` to the root `CLAUDE.md`. After an upgrade, run it
with `--refresh` to bring the guide up to date.

Without `--scope`, the scope is `local`: only your checkout, nothing to commit.
The files go in `.punt-labs/local/oo-ratchet/` and the import line in
`CLAUDE.local.md`:

```bash
uv run oo-ratchet enable
```

`enable` also adds the permission rules that let an agent run `oo-ratchet` to
the scope's `.claude` settings file, and turns the Claude Code plugin on in that
scope. `disable` takes the same `--scope`, removes the import line, the marker
and the rules `enable` added, turns the plugin off, and keeps the guide and the
baselines. Add these lines to `.gitignore`, because
local scope warns when git would commit one of its files:

```text
.punt-labs/local/
CLAUDE.local.md
.claude/settings.local.json
```

Both scopes leave a lock file, `.*.punt-import.lock`. When git does not already
ignore it, they list it in `.git/info/exclude`, so there is nothing to add.

To record that a repository keeps oo-ratchet off, run
`uv run oo-ratchet disable --scope project --opt-out` and commit the result.
`enable` then stops until someone runs
`enable --scope project --clear-opt-out`.

Neither command sets up a gate; the sections below do. Details:
[Commands and Options](REFERENCE.md#commands-and-options).

## Choose Gates and Their Order

A gate is one check that compares your code against a recorded state. Turn
them on one at a time, in this order. Each step is its own pull request.

| Step | Gate | Why this order |
|------|------|----------------|
| 1 | `suppressions` | No setup. It counts `noqa` and `type: ignore` comments and needs no config. |
| 2 | `oo` | No setup. It records today's scores and stops them from getting worse. |
| 3 | `coupling` | No setup. Same idea for imports and class cohesion. |
| 4 | `layers` | Needs a ring table you write. See the Clean Architecture guide below. |
| 5 | `design` | Best after `layers`, because the layer rules need the table. |

A ring is a named layer of the package, such as `domain`. The `layers` gate
fails when a module imports from a ring it may not use.

## Adopt the Baseline Gates

A baseline is the saved scores for each file, kept in a JSON file in
`.punt-labs/oo-ratchet/`. The first `update` writes it. Run these from the
repository root, once per gate, with your package directory in place of
`src/shop/`:

```bash
uv run oo-ratchet suppressions update src/shop/
```

```bash
uv run oo-ratchet oo update src/shop/
```

```bash
uv run oo-ratchet coupling update src/shop/
```

The `oo` and `coupling` updates print each file they recorded as
`backfilled`. The `suppressions` update prints the counts by category. Commit
the new files in `.punt-labs/oo-ratchet/`: `oo-baseline.json`,
`coupling-baseline.json`, `suppression-baseline.json` and the `.jsonl` audit logs
next to them.

From then on, `check` compares your branch with the main branch. In a pull
request, pass the merge-base SHA, the commit where your branch left main. An
explicit `origin/main` would also pull in later main changes.

```bash
uv run oo-ratchet oo check src/shop/ --base-ref "$(git merge-base origin/main HEAD)" --require-base
```

Here is a real failure, from a branch that added a class with an explicit
`__init__` and one `noqa` comment. Rows for metrics that passed and one
`FAIL: baseline out of date` line are left out:

```text
File                                     Metric                       Baseline    Current    Delta     Status
------------------------------------------------------------------------------------------------------------
src/shop/application/checkout.py         encapsulation_ratio             1.000      0.000   -1.000  REGRESSED
src/shop/application/checkout.py         init_violations                 0.000      1.000   +1.000  REGRESSED
src/shop/application/checkout.py         public_attr_violations          0.000      1.000   +1.000  REGRESSED
FAIL: regression detected
  src/shop/application/checkout.py: encapsulation_ratio
  src/shop/application/checkout.py: init_violations
  src/shop/application/checkout.py: public_attr_violations
FAIL: no metric improved on any touched file
```

Fix the code, run `update` again for the changed files, and commit the
rewritten baseline with your change. `update` never records more than `check`
accepts against the same base; for `suppressions` that can be higher than a
stale total in the baseline file. [Changing a Baseline Later](#changing-a-baseline-later) covers the
audited ways to accept a worse score.

On the first run, before any baseline exists on `main`, `check` prints
`No baseline at base or origin/main tip -- first-adoption bootstrap pass` and
passes.

## Settings in pyproject.toml

All settings live in `pyproject.toml` under `[tool.oo-ratchet]`. With none,
the strict defaults apply. An unknown key inside a table is an error, not
ignored: a typo such as `bogus = 1` under the coupling table prints
`FAIL: unknown [tool.oo-ratchet.coupling] keys: ['bogus']` and exits 1.

### Mode Setting

Each baseline gate (`oo`, `coupling`, `suppressions`, `layers`)
takes a `mode` in its own table, `advise` or `enforce`. With none, the mode is
`enforce`.

```toml
[tool.oo-ratchet.suppressions]
mode = "advise"
```

In `advise` mode `check` prints the same report and exits 0 when the
failure is a measured one: a regression, no improvement, a suppression
increase, a new or stale layer violation, or a baseline row out of date. A
run that could not reach a verdict still exits 1: an unresolvable or empty
base, an unreadable or corrupt baseline, a Python source file that does not
parse, a refused write. A malformed or unreadable `pyproject.toml` is not
softened either: `oo check` exits 2 naming the file, and `coupling`,
`suppressions` and `layers` report it with their own message and exit 1.
Writes (`update`, `relax`, `rebaseline`) are never softened.

The `mode` is read from the pyproject the gate reads its own settings from:
the repository root's for `oo`, `coupling` and `suppressions`, and the nearest
one above the source for `layers`. That search stops at every checkout root,
so a repository nested inside another project never reads that project's
policy:

- A `.git` directory is a root.
- A `.git` file is a root unless git places the checkout in a superproject
  (`git rev-parse --show-superproject-working-tree` prints a path). A linked
  worktree (`git worktree add`) and a `--separate-git-dir` repository are
  roots. A linked worktree is recognized without git, because its gitdir holds
  `commondir`; git runs only to tell a submodule from a `--separate-git-dir`
  repository, with `core.fsmonitor` and hooks turned off and the caller's
  `GIT_CONFIG_*` settings (such as `safe.directory`) kept.
- A submodule, the one case git places in a superproject, is no root. It
  belongs to the project above it and reads that project's `pyproject.toml`
  when it has none of its own.
- A `.git` entry that cannot be classified fails the run with an error naming
  it (exit 2). That covers a `.git` file whose gitdir is missing, unreadable,
  empty or not a directory, a `.git` symlink to a missing target, a `.git`
  that is a fifo or other special file, and git failing to answer.

The goal, telemetry and source-selection settings are found the same way;
telemetry turns capture off instead of failing. In `layers`, a scalar `mode` is the setting;
a table named `mode` is a layer called `mode`.

The mode that binds a `check` is the stricter of the working tree's and the
base commit's (`--base-ref`, else the merge base with `origin/main`). A change
that adds `mode = "advise"` is still enforced until it is on the base; the
report then ends with
`mode advise in this change is not effective until it is on the base`. A
`check` whose base cannot be resolved or read is enforced too: a base that
cannot be read cannot vouch for `advise`. When advise softens a failure to exit
0, the report ends with `advise mode: exit 0; enforce mode would exit 1`.
Under advise a stale baseline row looser than the real score becomes the base
later, so a later switch to `enforce` protects less.

Any other value, such as `mode = "warn"`, exits 2 with an error naming the
value, before the gate runs. So does an unknown key beside `mode` in the `oo`
or `suppressions` table (`mdoe = "advise"`), and a `mode` directly under
`[tool.oo-ratchet]`. The `layers` mode sits in the same
`[tool.oo-ratchet.layers]` table as the rings; it is not a ring. `design`
has no `mode`: `design list` and `design diff` always exit 0, and only
`design check` can exit 1.

### Coupling Settings

```toml
[tool.oo-ratchet.coupling]
stateless-values = "any"

[tool.oo-ratchet.coupling.caps]
"src/pkg/facade.py" = { efferent_coupling = 20 }
```

- `stateless-values` decides which classes the cohesion score (LCOM, the
  share of method pairs that touch no common field) skips. `"dataclass"` is
  the default: it skips only `@dataclass` or `__slots__ = ()` classes that
  store no instance state. `"any"` skips every class that never writes a
  private `self._*` attribute.
  Under either value an enum whose body names no attribute of `self` is
  skipped: its members are its values.
- `caps` replaces one metric's default target for one exact
  repository-relative file path. The example lets a wiring file import 20
  modules instead of 10. A cap applies to that file only. For
  `efferent_coupling`, `max_lcom` and `avg_lcom` the cap is also how far the
  value may rise without a regression, once the cap is on the base branch.
- Three kinds of file need no cap for their imports or names: `__main__.py`
  (20 imports, 100 names), a module in the `entry` ring of the layers table
  (20 imports), and a package `__init__.py` that only imports names and sets
  `__all__` (100 of each). Put the module that wires the program together in
  the entry ring before you write a cap for it. A cap on such a file still
  wins.

### Layers Settings

The `layers` and `design` gates read the ring table. The fixed four-ring form
names the rings `entry`, `adapters`, `application` and `domain`. Each ring is
a list of dotted module names, and a trailing `*` matches everything below it:

```toml
[tool.oo-ratchet.layers]
entry = ["shop", "shop.cli"]
adapters = ["shop.adapters", "shop.adapters.*"]
application = ["shop.application", "shop.application.*"]
domain = ["shop.domain", "shop.domain.*", "shop.rules", "shop.helpers"]
```

A module may import only its own ring or one nearer the domain. `domain` may
import only `domain`, and no IO module. The table can also declare your own
layer names. See [What the Gate Checks](LAYERS.md#what-the-gate-checks).

### Suggest Settings

`layers suggest` guesses a ring from a package name. Rename the names it
looks for with the `domain`, `application` and `adapters` keys. The `io` key
adds modules that count as IO, for `layers suggest`, for `layers check` and for
the design check's `domain-io` rule
([IO Libraries](LAYERS.md#io-libraries)). `layers suggest` exits 1 on any other
key, a value that is not a list, or an `io` entry that is not a dotted module
name; `layers check` exits 1 on another key or a bad `io` entry too:

```toml
[tool.oo-ratchet.suggest]
domain = ["logic"]
io = ["picamera"]
```

### Telemetry Settings

Each run records one local usage event with an outcome and a duration (see
[Diagnostics and Usage Telemetry](REFERENCE.md#diagnostics-and-usage-telemetry)).
One key under `[tool.oo-ratchet]` controls it:

```toml
[tool.oo-ratchet]
telemetry = false
```

- `telemetry = false` turns capture off for this project. The default is
  `true`. `PUNT_TELEMETRY=off` and `OO_RATCHET_TELEMETRY=off` in the
  environment also turn it off, and any one of the three wins.
- Retention is not a project setting. The store is shared by every
  repository on the machine and events carry no project key, so retention is
  the 90-day default for all of them. A `telemetry-retention-days` key is
  ignored.

### Source Selection

A package split across several directories is one scan. Name the shared
top-level package and its roots:

```toml
[tool.oo-ratchet]
namespace = "punt_lux"
roots = ["packages/*/src/punt_lux"]
```

The details are in
[Namespace Workspaces](REFERENCE.md#namespace-workspaces).

### A Repository with Several Packages

There are two cases, and they are set up differently.

**One package in several directories.** The directories share one top-level
import name, such as `src/punt_lux` and `packages/punt-lux-client/src/punt_lux`.
This is one scan. Set `namespace` and `roots` as above and run each command
once with no source, or pass the roots with `--namespace`:

```bash
oo-ratchet oo check --namespace punt_lux \
  src/punt_lux packages/punt-lux-client/src/punt_lux
```

Each root is the package directory itself, not the `src` above it.

**Separate packages.** The directories have different import names, such as
`src/shop` and `packages/tools/src/shop_tools`. Each is its own scan: run every
command once for each package. Passing both to one command exits 2.

```bash
oo-ratchet oo check src/shop
oo-ratchet oo check packages/tools/src/shop_tools
```

- The `oo` and `coupling` baselines are shared. Every package writes its rows
  to the same files in `.punt-labs/oo-ratchet/` at the repository root, keyed by
  repository-relative path, so the runs do not overwrite each other.
  `rebaseline --reason TEXT` and `oo reconcile` write the rows of the package
  they are given and keep the others. When release notes ask for a reset
  after an upgrade, run it once for each package.
- `suppressions` keeps one total, not a row per file. Run
  `suppressions check --base-ref origin/main` once for each package: it counts
  that package at the base again, so every package is guarded. Run
  `suppressions update` for the main package only; a second package would
  replace the total with its own.
- `[tool.oo-ratchet]` holds one `namespace` and `roots`. Use it for the main
  package and name the others on the command line.
- A package with its own `pyproject.toml` can hold its own goal tables:
  `goal show` reads the `pyproject.toml` nearest the package it scans,
  whichever directory it is run from.
- With one `pyproject.toml`, the goal tables are shared: `goal show` counts
  the gaps of the package it scans against the same allowances. Set each
  `allow` to the largest count any one package has.
- In the Makefile, give each package a variable and list every run:

```make
SHOP = src/shop
TOOLS = packages/tools/src/shop_tools

check-oo:
	uv run oo-ratchet oo check $(SHOP) $(OO_BASE)
	uv run oo-ratchet oo check $(TOOLS) $(OO_BASE)
```

### Goal Targets

The goal is where the code should end up. `goal show` measures it; the gates
do not read it. Declare one table per check you want measured:

```toml
[tool.oo-ratchet.goal]
mode = "advise"          # default mode of the tables below; trade-cap = 5 by default

[tool.oo-ratchet.goal.layers]
mode = "enforce"
allow = 0

[tool.oo-ratchet.goal.oo]
allow = 0
```

- The checks are `layers`, `design`, `design-advisory`, `oo`, `coupling` and
  `suppressions`. At least one table is required, and an unknown key or check
  exits 2.
- `allow` is how many gaps (problems the check counts) the target allows; the
  default is 0. A check is met when its gaps are at or under `allow`.
- `mode` is `advise` (the default) or `enforce`. `goal show` exits 1 only when
  an `enforce` target is not met; an `advise` target over its allowance prints
  `NOT MET` and exits 0.
- `design` counts the gate-capable rules by default and `design-advisory` the
  rest. Each takes an optional `rules` list to narrow its set. `design` may
  enforce only gate-capable rules, and `design-advisory` refuses
  `mode = "enforce"`. With a `layers` table, the layer rules are counted
  there, not under `design`.
- `design-advisory` takes the `reviewed` list below.
- `suppressions` takes the `accept` table below.
- `[tool.oo-ratchet.goal]` itself takes only `mode`, `trade-cap` (how many
  lower-level gaps a fix may add while clearing a higher one, default 5) and
  `llm` (the advisor, below).

An allowance only tightens. `goal show --base-ref REF` warns when a change
raised one (see [Goal Guard](#goal-guard-goal-show---base-ref-ref)).

`goal show` lists fixes by priority, enforced checks first. A problem's size is
how far over its limit it is, as a share of the limit.
File measures, oversized code and entry functions are sized so; every other
problem has size 1.
Priority is the size times the weight of the problem's tier:

| Tier | Weight | Problems |
|------|--------|----------|
| 0 | 4 | A forbidden import between layers; an oversized module, class or function |
| 1 | 2 | A design problem in a class |
| 2 | 1 | A measure of one file, a suppression comment |

### Recording a Reviewed Design Finding

A finding of an advisory rule is a judgement call: `design list` prints when
to leave each rule's findings. A repository that looked at one and left it on
purpose records it, with the reason:

```toml
[tool.oo-ratchet.goal.design-advisory]
allow = 0

[[tool.oo-ratchet.goal.design-advisory.reviewed]]
rule = "primitive-params"
path = "src/shop/fields.py"
symbol = "connect"
reason = "host, port and timeout are passed straight to the socket library"
```

`path` is the file, relative to the folder that holds this `pyproject.toml`.
`rule` and `symbol` are as `design list` prints them. A recorded finding is
not counted and not ranked, so the fix list moves on to the next one, and the
target can be met with `allow = 0`. `goal show` prints how many findings are
recorded, and `--json` gives the number as `reviewed` on the target.

A record names exactly one finding. When several findings share the rule, file
and symbol (one function can hold two data clumps), `goal show` exits 2 and
lists the detail of each; add `detail` with the one meant:

```toml
detail = "host, mode, port, user"
```

What follows a `;` in a detail is a measure that changes with the code, so it
is not compared: the detail as `design list` prints it matches too.

Every record needs `rule`, `path`, `symbol` and `reason`, and a `reason` that
is not blank. These exit 2:

- a record whose file was scanned and that matches no finding (the code
  changed: remove the record), or whose file is no file of the project;
- a record that matches several findings;
- a record of a rule the target does not count. By default that is every
  gate-capable rule; one that the target's own `rules` list names can be
  recorded;
- a record of a Tier 0 rule (`domain-io`), which is always fixed;
- an unknown rule or key, and the same record twice.

A record of a file outside the scanned source is left alone, so one goal table
serves several packages and a scan of one folder. A smell that `goal propose` judges can be left out the same way. The `rule` is
the smell's name, and `path` and `symbol` are as `goal propose --shortlist`
prints them, without the line number:

```toml
[[tool.oo-ratchet.goal.design-advisory.reviewed]]
rule = "Mysterious Name"
path = "src/shop/fields.py"
symbol = "connect.fd"
reason = "fd is what every reader calls a file descriptor"
```

The three names are `Mysterious Name`, `Comments` and
`Alternative Classes with Different Interfaces` (its `symbol` is `First /
Second`, its `path` the first class's file). A function can hold several
comments: a `Comments` record leaves out all of them, unless `detail` gives the
first line of the one meant, up to any `;`; its first 160 characters are
compared. For the other two names the `rule`, `path` and `symbol` name the
place, and a `detail` is not compared. A smell record is not counted in
`reviewed`, and one whose symbol is gone is not reported; one whose `path` is no
file of the project exits 2, as any record does.

`goal summary` measures
each commit with the records its own `pyproject.toml` holds, and does not fail
when a commit lacks a recorded finding. `reviewed` is read
for `design-advisory` only. `design list`, `design diff` and `design check`
still report the finding. `goal show --base-ref` warns when `reviewed` gained
a record since the merge base.

### Accepting a Per-File Ignore

The `suppressions` target counts every rule listed under a pattern of ruff's
`per-file-ignores` as a gap. A repository that keeps one on purpose, such as
`S101` for tests, where the assert is the test, names it:

```toml
[tool.oo-ratchet.goal.suppressions]
allow = 14

[tool.oo-ratchet.goal.suppressions.accept]
"tests/*" = ["S101"]
```

Each `pattern = [rules]` pair removes one gap and nothing else. The pattern is
written as it stands in the root `pyproject.toml`; an ignore of any other ruff
config is named with its file, as in `"pkg/ruff.toml:tests/*"`. A pair that is
not an ignore exits 2. `accept` is read for the
`suppressions` target only, and without it nothing changes. The gate and its
baseline still count the ignore, so `suppressions check` fails when the total
rises, accepted or not. `goal show --base-ref` warns when `accept` gained a
pair since the merge base.

The count reads the ruff configs git lists that can govern the scanned source:
those above it, those inside it, and the files they `extend`. The root
`pyproject.toml` counts even when git ignores it. A counted config
that does not parse fails the gate when its text holds `per-file-ignores` or
`extend`, since ruff may still read it; see [which configs count](REFERENCE.md#targets-and-counting-rules).

### Goal Summary and Guide

An allowance is debt, not a finish line. When every target is met but gaps
remain within the allowances, `goal show` lists them as the next fixes, and the
`goal guide` session fixes them and lowers each `allow` to the count reached.

`goal summary` and `goal guide` read the same `[tool.oo-ratchet.goal]` tables
as `goal show`; they add no settings.

```bash
oo-ratchet goal summary src/shop --since 1a2b3c4
oo-ratchet goal summary src/shop --since 1a2b3c4 --json
oo-ratchet goal guide
```

`--since` names the commit a session started at; without it the summary starts
where the branch forked from `main` on its first-parent history (the merge base
when `main` was never merged in). It must be on the first-parent path to `HEAD`. The summary measures that commit and each later
commit on that path, each in a detached `git worktree` under the system
temporary directory, and removes it afterwards (a removal that fails logs a
warning with the path and says that `git worktree prune` clears a leftover
registration). The source directory must exist at every one of those commits,
and the repository's own `pyproject.toml` at each commit supplies any layer
rules. Uncommitted edits, including edits to the goal tables, are not measured.

The summary reports the checks `HEAD`'s goal tables declare. Each commit's
`allow`, `rules`, `accept` and `reviewed` come from its own
`pyproject.toml`, so a block shows the allowance that commit had. A commit with
no table for a check still shows the count, counted as `HEAD`'s table counts,
and says `no allowance declared at this commit` (`null` in `--json`). An ignore
that `HEAD` accepts and such a commit does not have is skipped. When a
commit changes `rules`, `accept` or `reviewed`, its block says the goal table
changed what is counted, since that part of the change is not code. What such a
commit worked and added is still compared with the commit before under that
commit's counting rules. A goal
table that cannot be validated at any of the commits exits 2 and names it.

Exit codes: 0 the table was printed, 1 an enforce-mode target is not met at the
last commit, 2 no answer was possible (a `SHA` that does not name a commit or is
not on the first-parent path to `HEAD`, no `--since` and no `origin/main` to
default to, `HEAD` with no goal
table, a source directory or `pyproject.toml` absent at a commit, a failed
checkout, an unparseable file). An agent that loops on exit 1 never mistakes a
failure to measure for "not met yet".

`goal guide` prints the agent instructions for the `improve` slash command. It
takes no arguments.

### Goal Advisor: `goal propose`

`goal propose SRC [--cause ID] [--json] [--dry-run-prompt] [--shortlist]` is the only command
that can send source to a model. It needs the key variable and the verb itself;
there is no repository switch to turn it on.

With no `--cause`, the model chooses the next step. Two requests are made. The
first carries every finding (each cause with its tier, size, modules and
problem, including causes within a check's allowance), the allowance and mode of
each check and each module's ring, and asks which step, or at most three steps,
comes next, working from the large structure down to the details. It carries no
source. The reply names the causes each step clears and files to read first; a
cause that was not offered is refused and a file path that is not a plain
relative path is dropped. The second request carries the source of the modules
involved and asks for the plan of those steps. The plan is not comprehensive: the
agent makes the change, the gauges measure it, and the next run asks again. The
plan's summary ends with "Predicted impact on the score:", the model's guess at
which problems the steps clear and how the tier counts should move. It is a
prediction, not a measurement; nothing checks it. When
the findings do not fit in `max-prompt-bytes`, the least important causes are left
out and the count is stated. A further request carries the source lines of the
shortlisted code smells ([Smells the advisor judges](REFERENCE.md#smells-the-advisor-judges)),
when there are any. `--dry-run-prompt` prints the first request and the smell
request. With `--cause ID`, one request plans that cause. All settings are optional, in
`[tool.oo-ratchet.goal.llm]`:

| Key | Default | Meaning |
|-----|---------|---------|
| `enabled` | `true` | `false` forbids `goal propose`: it exits 2 before any network use |
| `model` | the `high` tier | a tier (`low`, `medium`, `high`) or an exact model id; else the `OO_RATCHET_MODEL` variable |
| `effort` | the model's own | `low`, `medium` or `high`: the reasoning effort, sent as `reasoning.effort` |
| `api-key-env` | `"OPENAI_API_KEY"` | the name of the variable holding the key; the key is never in a file |
| `timeout-seconds` | `60` | per request |
| `max-prompt-bytes` | `60000` | refuse to send more |
| `max-reply-bytes` | `1048576` | the largest reply the tool parses |
| `max-steps` | `12` | steps a plan may hold |
| `attempts` | `2` | calls for one cause; only an unparseable reply is retried |
| `exclude` | `["**/.env*", "**/*.pem", "**/*.key", "**/*secret*"]` | files never sent; a setting adds to these, it cannot remove one |

The base URL is not a setting: a repository file must not choose where the key
and the source go. It comes from the environment variable
`OO_RATCHET_LLM_BASE_URL` (https, or http to a loopback host); the default is
`https://api.openai.com/v1`. Every request sets `store: false`. The `llm` table
is validated by `goal show` and `goal propose` (the verbs that read the work tree), used or not, and an unknown key exits 2.
`--dry-run-prompt` prints the request bodies and sends nothing; it needs the same
two consents. `--shortlist` needs neither: it lists the smell places and sends
nothing.

```bash
oo-ratchet goal propose src/shop --shortlist        # list the smell places; no key
export OPENAI_API_KEY=...
oo-ratchet goal propose src/shop --dry-run-prompt   # see what would be sent
oo-ratchet goal propose src/shop                    # ask for the plan
```

| Exit | Meaning |
|------|---------|
| 0 | A plan was printed, nothing was left to propose, or `--dry-run-prompt` or `--shortlist` printed what it was asked for |
| 1 | No usable smell answer, or no usable plan: the model call failed, the reply did not parse within `attempts`, or the plan was rejected (a path outside the repository, too many steps, a blank step, the same change to the same file twice) |
| 2 | Refused before any network use: the key variable is unset, `enabled = false`, the prompt is over `max-prompt-bytes` (the message gives both numbers), a bad `llm` key, or an unknown `--cause` |

Telemetry records one `oo-ratchet.goal.proposal` event per plan asked for: the
outcome (`planned`, `rejected-path`, `rejected-reply` or `model-error`),
the provider, the wall time and the step count. No path, prompt, model name or
reply text is recorded.

### Goal Guard: `goal show --base-ref REF`

An agent that cannot reach its target can edit the target. `--base-ref` makes
that visible: `goal show` compares the goal tables at the merge base of `REF` and
`HEAD` with the working tree, and prints
`WARNING: target changed since <sha>: <what changed>` when an `allow` rose, a
target was removed, an `enforce` mode became `advise`, a `design` target stopped
counting a rule (its `rules` list shrank), an `accept` table gained a pair, a
`reviewed` list gained a finding, or `trade-cap` rose. By
default it is a warning only: exit codes are unchanged. The base is read from the nearest
`pyproject.toml` of the source directory (the one `goal show` uses) inside a
scratch checkout of the merge base, so a nested project in a monorepo works.
A `pyproject.toml` that git sees as renamed since the base is read under its old
name, so renaming a project folder does not hide its goal. A source directory
that was already at the base under a goal is compared with that goal. When git
does not see a rename (the file was rewritten along the way, or moved without `git add`), the
goal is compared with the nearest `pyproject.toml` above the new path at the
base; when that declares no goal, a raised allowance is not reported.

```bash
oo-ratchet goal show src/shop --base-ref origin/main
oo-ratchet goal show src/shop --base-ref origin/main --json   # target_changed
make check-goal GOAL_BASE="--base-ref origin/main"
oo-ratchet goal show src/shop --base-ref origin/main --fail-on-loosened       # exit 1
```

`--fail-on-loosened` makes the same finding fail: `goal show` exits 1 and ends
with `FAILED: the goal loosened since <sha> (--fail-on-loosened)`. Use it in CI
where nobody reads the warning. A change that must raise a target then fails
until someone runs that step without the flag. The flag needs `--base-ref`;
without it `goal show` exits 2, because nothing would be compared.

A base with no `pyproject.toml`, or none with a goal table, has no target to
loosen and never warns. An unresolvable `REF`, no merge base (a shallow clone),
a `REF` starting with `-`, or an invalid goal table at the base exits 2.
Without `--base-ref`, nothing is compared; `--json` still says
`"target_changed": false`.

## Adopting Clean Architecture with oo-ratchet

This guide takes a package from "no layer rules" to two CI gates: the
`layers` gate (a baseline of forbidden import edges that only shrinks) and
the `design` gate (no new finding of a rule that is reliably right).
The scratch package `shop` has `domain`, `application` and `adapters`
subpackages, a `cli.py` and two loose modules.

The four rings are `entry` (wires things together, the outermost),
`adapters` (IO), `application` (use cases) and `domain` (pure rules). A
module may import only its own ring or one nearer the domain. `domain` may
import only `domain`, and no IO module.

### 1. Ask for a Starting Table

```bash
uv run oo-ratchet layers suggest src/shop/
```

The command writes nothing and exits 0. It exits 1 when a
`[tool.oo-ratchet.suggest]` table is invalid. It prints a starter
`[tool.oo-ratchet.layers]` table, then three comment lists and a summary
line, each entry with its reason:

- `# Ring from declaration, name or entry evidence:` modules whose ring
  someone declared or named. A declaration is a module-level
  `__ring__ = "domain"`, one of `entry`, `adapters`, `application` or
  `domain`. It is read from the syntax tree and the module is never imported.
  Otherwise a package name decides: `domain`, `model`, `models`, `core` mean
  domain; `application`, `usecases`, `use_cases` mean application; `adapters`,
  `adapter`, `infra`, `infrastructure` mean adapters. Your own names go in a
  `[tool.oo-ratchet.suggest]` table. The one ring taken from evidence is
  `entry`: a module importing `argparse` or `typer`, or a `[project.scripts]`
  target.
- `# Conflicts:` a module whose declared or named ring evidence refutes. A
  `domain` module that reaches IO, directly or through the modules it
  imports, is a conflict, and the reason prints the chain. The header lists
  the libraries counted as IO. Add your own with `io = ["picamera"]` under
  `[tool.oo-ratchet.suggest]`
  ([IO Libraries](LAYERS.md#io-libraries)).
- `# Unclassified:` no declaration and no package name. The reason shows what
  IO the module reaches.
- `# Summary:` the counts.

On `shop` the table and lists were:

```text
[tool.oo-ratchet.layers]
entry = [
    "shop",
    "shop.cli",
]
adapters = [
    "shop.adapters",
    "shop.adapters.*",
]
application = [
    "shop.application",
    "shop.application.*",
]
domain = [
    "shop.domain",
    "shop.domain.pricing",
    "shop.rules",
]

# Ring from declaration, name or entry evidence:
#   shop: entry (package root (placed in entry by vox, lux and z-spec))
#   shop.adapters: adapters (name convention: package `adapters`; reaches no IO)
#   shop.adapters.store: adapters (name convention: package `adapters`; reaches IO: shop.adapters.store -> json)
#   shop.application: application (name convention: package `application`; reaches no IO)
#   shop.application.checkout: application (name convention: package `application`; reaches no IO)
#   shop.cli: entry (imports argparse, console script shop)
#   shop.domain: domain (name convention: package `domain`; reaches no IO)
#   shop.domain.pricing: domain (name convention: package `domain`; reaches no IO)
#   shop.rules: domain (__ring__ marker; reaches no IO)

# Conflicts:
#   shop.domain.export: CONFLICT (name convention: package `domain` says domain, but reaches IO: shop.domain.export -> json)
#   shop.domain.ledger: CONFLICT (name convention: package `domain` says domain, but reaches IO: shop.domain.ledger -> shop.adapters.store -> json)

# Unclassified:
#   shop.helpers: unclassified (no declaration or package name convention; reaches no IO)

# Summary: 7 of 12 modules ring-assigned from a declaration or name, 2 from entry evidence, 2 conflicts, 1 unclassified.
```

(The header comments are left out here.) Nothing is applied for you: a wrong
ring silently passes forbidden imports, so a person reads every reason first.
The full rules are in
[Starter Table From suggest](LAYERS.md#starter-table-from-suggest).

### 2. Write or Correct the Table

Copy the table into `pyproject.toml`, then fix it by hand. The two conflicts
are real: `shop.domain.export` imports `json` and `shop.domain.ledger`
imports an adapter. A conflict stays out of the suggested table, so decide for
each: move the code (the right fix), or keep it in `domain` for now and
baseline it in step 3. The unclassified `shop.helpers` is pure, so it joins
`domain`. You can also write `__ring__ = "domain"` in the module. The table
`shop` ended up with:

```toml
[tool.oo-ratchet.layers]
entry = ["shop", "shop.cli"]
adapters = ["shop.adapters", "shop.adapters.*"]
application = ["shop.application", "shop.application.*"]
domain = ["shop.domain", "shop.domain.*", "shop.rules", "shop.helpers"]
```

If you copy the suggested table as it is, `layers check` refuses it, because the
conflicts and unclassified modules are unassigned:

```text
FAIL: the layer contract does not cover the package:
  unassigned module: shop.domain.export
  unassigned module: shop.domain.ledger
  unassigned module: shop.helpers
```

### 3. Baseline Today's Violations

With the table complete, `layers check` lists what violates it:

```bash
uv run oo-ratchet layers check src/shop/
```

```text
FAIL: layer violations not in the baseline:
  shop.domain.export -> json  (domain -> io)
  shop.domain.ledger -> shop.adapters.store  (domain -> adapters)
  domain purity: move the IO behind a port in the application layer, implemented in an adapter; or accept the edge once with `oo-ratchet layers update --allow-config-change --source <ref>`
```

Adopt them as the first baseline. A first `layers update` needs no extra
option. It writes `.punt-labs/oo-ratchet/layers-baseline.json` and appends
`.punt-labs/oo-ratchet/layers-audit.jsonl`:

```bash
uv run oo-ratchet layers update src/shop/
```

```text
Wrote /path/to/repo/.punt-labs/oo-ratchet/layers-baseline.json
  violations: 2 (0 removed)
```

Commit the table, both files and the code in one change. On a branch,
`layers check` compares against a base commit, so the base must exist locally
(`git fetch origin main`). Pass the merge base, as this repository's CI does:

```bash
uv run oo-ratchet layers check src/shop/ --base-ref "$(git merge-base origin/main HEAD)" --require-base
```

```text
PASS: 12 modules scanned, 0 unassigned, 2 baselined layer violations, none new/stale
```

### 4. Shrink It

Fix a violation. Here `shop.domain.ledger` takes its prices as an argument
instead of importing the store. `layers check` now says the baseline is
stale, and `layers update` drops the entry. It never adds a violation:

```bash
uv run oo-ratchet layers check src/shop/ --base-ref "$(git merge-base origin/main HEAD)" --require-base
```

```text
FAIL: baseline entries that no longer violate (layers update):
  shop.domain.ledger -> shop.adapters.store
```

```bash
uv run oo-ratchet layers update src/shop/
```

```text
Wrote /path/to/repo/.punt-labs/oo-ratchet/layers-baseline.json
  violations: 1 (1 removed)
```

`--base-ref`, `--require-base` and `--tripwire` are options of `layers check`
only. `layers update` does not take them, so passing one is a usage error
(exit 2):

```text
oo-ratchet: error: No such option: --base-ref
Run oo-ratchet -h, or the command with -h, for its usage.
```

A new violation is refused by `layers update`. For a purity edge, such as
`shop.domain.pricing -> os`, the refusal names the way out:

```text
FAIL: refusing to baseline new layer violations:
  shop.domain.pricing -> os
  domain purity: move the IO behind a port in the application layer, implemented in an adapter; or accept the edge once with `oo-ratchet layers update --allow-config-change --source <ref>`
```

Accepting it once, as its own reviewed change, takes `--allow-config-change`.
That option admits these edges to IO, and the rows of a reviewed policy
tightening (imports already in the base code that the new policy forbids); it
never admits an import the change itself adds
([Adopting Domain Purity Edges](LAYERS.md#adopting-domain-purity-edges)):

```bash
uv run oo-ratchet layers update src/shop/ --allow-config-change
```

```text
Wrote /path/to/repo/.punt-labs/oo-ratchet/layers-baseline.json
  violations: 2 (0 removed)
```

The audit row records `"config_change":true`. This applies to a change made
after the adoption change has merged, so the base contains the baseline.
Then `layers check` against a base that lacks the edge fails until you pass
`--allow-config-change` to it as well, in that one change:

```bash
uv run oo-ratchet layers check src/shop/ --base-ref "$(git merge-base origin/main HEAD)" --require-base --allow-config-change
```

```text
PASS: 12 modules scanned, 0 unassigned, 2 baselined layer violations, none new/stale
```

Without the option, the same check exits 1 and prints `FAIL: baseline holds
edges the base <sha> did not` and `FAIL: edges that violate under the base
config, not in the base baseline`, each followed by the edge and the purity
hint. After that change merges, drop the option from CI. While
the base has no baseline at all, as in the adoption pull request itself, the
whole baseline is the first one and a purity edge passes without the option. If
`main` gained the baseline after you branched, merge `main` first so the
comparison runs.

To draw the rings, `layers show --json` prints `module_rings`, `ring_edges`
and `marked_violations` along with `modules`, `violations` and `unassigned`:

```bash
uv run oo-ratchet layers show src/shop/ --json
```

### 5. Add the Design Gate

`design` finds smells the import baseline cannot. `design list` prints every
finding. `design diff --base-ref REF` scans the base commit (the merge base of
`REF` and `HEAD`) and reports only the findings your change adds and removes;
both always exit 0. `design check --base-ref REF` reports the same, and exits
1 when the change adds a finding of a gate-capable rule, printing the added
keys:

```bash
uv run oo-ratchet design check src/shop/ --base-ref origin/main
```

For a branch that adds `shop/domain/audit.py`, importing the application
layer from `domain`, the command exited 1 and printed:

```text
oo-ratchet design check: 1 added gate-capable finding(s): (layer-import, shop.domain.audit, checkout)
would-fail: tier0 (base-ref; advisory)
merge-base: 47063191f5fd73325ae5af60033cbfc658c126fa
tier0 added (1):
  (layer-import, shop.domain.audit, checkout)
tier0 removed (0):
tier1 added (0):
tier1 removed (0):
tier2 deltas:
```

The per-file OO metric rows that follow are left out. On a branch with no
added finding it exits 0 and prints `neutral`. A change that adds an advisory
finding, or regresses an OO metric, prints `would-fail: tier1` or `tier2` and
still exits 0, because `design check` blocks only added findings of
gate-capable rules. `design check` and `design diff` require `--base-ref`;
without it the command is a usage error (exit 2):

```text
oo-ratchet: error: Missing option '--base-ref'.
Run oo-ratchet -h, or the command with -h, for its usage.
```

A `REF` with no merge base with `HEAD` exits 2 too:

```text
oo-ratchet design check: error: --base-ref has no resolvable merge base with HEAD
```

The adoption change is the one exception. `design` reports layer findings only
where a layer table exists, and the base commit has none, so every forbidden
import the table leaves in the first baseline counts as added. On the `shop`
adoption branch (table plus two baselined violations),
`design check src/shop/ --base-ref <pre-adoption sha>` exited 1 and
listed `(domain-io, shop.domain.export, json)` and
`(layer-import, shop.domain.ledger, load)` as added. So in the adoption change
and its `main` run, run the design step as `design diff`. It exits 0 and
only reports. Switch to `design check` in the next change. From then on the
base has the table: a branch that touched only `helpers.py` exited 0 and
printed `neutral`.

Only the rules measured right at least 90% of the time on vox, quarry, lux and
z-spec gate. The method and the raw labels are in
[`docs/architecture/b4-design-precision.md`](architecture/b4-design-precision.md).

The gate-capable rules are `layer-import`, `unlayered-module`, `thick-entry`,
`size-cap` and `stateless-single-method`. The first four state a fact about the
code, so their precision is relative to your layer table and the stated
ceilings. `hollow-class`, `split-class` and `private-bundle` gate as well: a change
that adds a class that is one function, a subclass that is one method of its
base, or a private class that only carries another class's fields, exits 1. So do `near-copy` and `misplaced-class`: a third small
class that differs from two others only in its data, or a class in a module of
its own that one other module uses. An existing class that becomes misplaced
does not fail the change. `empty-subclass` gates too: a change that adds a
subclass with an empty body, of a class of the tree, exits 1. So does
`thin-wrapper`: a change that adds a class of one field and no behaviour, held
by one class and named nowhere else. Every other rule
stays advisory. The
design gate matches findings by rule, module and symbol, so it is looser than
the `layers` gate on imports. The two gates are meant to run together.

The `shotgun-surgery` rule (three or more files that most commits change
together) and the changed-together count on a `misplaced-class` finding read git
history. They appear in `design list` only, and say nothing in a shallow clone or
under 20 commits, merges not counted. A CI job that wants them needs a full clone
(`fetch-depth: 0` in `actions/checkout`). `design list` fails when git fails.

### 6. Wire Both Into CI

Add two targets to the `Makefile`, as this repository does. The design target
has a `DESIGN_VERB` variable for the adoption change; this repository has
already adopted, so its own target always runs `design check`:

```make
check-layers:
	uv run oo-ratchet layers check src/shop/ $(LAYERS_BASE)
check-design:
	uv run oo-ratchet design $(DESIGN_VERB) src/shop/ $(DESIGN_BASE)
```

Define `DESIGN_VERB ?= check` next to `DESIGN_BASE`. The adoption change and
its `main` run pass `DESIGN_VERB=diff`, for the reason given in step 5. The
full Makefile and the workflow are in the next two sections.

On `shop`, `make check-layers LAYERS_BASE="--base-ref origin/main --require-base"`
printed the `PASS` line shown below, and
`make check-design DESIGN_VERB=diff DESIGN_BASE="--base-ref HEAD~1"` printed
the verdict and per-file rows.

The `main` form of the layers check, run directly on `shop` after the change
of step 4 merged:

```bash
uv run oo-ratchet layers check src/shop/ --base-ref HEAD~1 --require-base --tripwire
```

```text
PASS: 12 modules scanned, 0 unassigned, 1 baselined layer violations, none new/stale
```

`--tripwire` marks the run after a merge to `main`. A missing baseline at the
base then counts as the one-time adoption merge and passes. If the merge also
adds purity edges (step 4), the pull request check and the `main` run both
take `--allow-config-change`, and the next change removes it.

### 7. What to Commit, and What Fails Closed

Commit `.punt-labs/oo-ratchet/layers-baseline.json` and `.punt-labs/oo-ratchet/layers-audit.jsonl` with the code
that changes them, and the `[tool.oo-ratchet.layers]` table with
`pyproject.toml`. The design gate has no state file. `layers suggest` writes
nothing. Both files live in `.punt-labs/oo-ratchet/` at the root of the git
repository that holds the package, one baseline shared by every package in it.

The gates fail closed. A failure is never a silent pass:

- `layers check --base-ref REF --require-base` with an unresolvable `REF`
  prints `FAIL: cannot resolve --base-ref REF and --require-base is set` and
  exits 1. With `--require-base` and no `--base-ref`, an unresolvable merge
  base prints `FAIL: base ref unresolvable and --require-base is set`.
- `check` on a branch whose merge base cannot be found, with a baseline in
  the tree, prints `FAIL: cannot resolve merge-base (origin/main unfetched or
  stale) with an in-tree baseline present; fetch origin/main or pass
  --base-ref` and exits 1.
- A `pyproject.toml` that is malformed or cannot be read: `oo check` exits 2
  naming the file and the cause; `coupling`, `suppressions` and `layers`
  report it in their own `FAIL:` line and exit 1. A Python source file that
  does not parse keeps its existing exit (`design` exits 2, the others 1).
- A module no layer claims, or a layer that claims no module, fails
  `layers check` as unassigned, so a misspelled pattern cannot hide a package.
- A baseline entry for an edge that no longer exists fails `layers check`
  until `layers update` drops it, and a baseline that gained an edge over the
  base fails.
- `design diff` and `design check` with a bad ref, a bad layer table or a
  file that does not parse exit 2 rather than reporting an incomplete scan as
  an improvement.
- `update` and the other writes refuse under `GITHUB_ACTIONS=true` without
  `--allow-ci-write`.

## Makefile Targets

One target pair per gate keeps the commands in one place. The `*_BASE`
variables are empty by default and CI fills them in:

```make
SRC := src/pkg/
OO_BASE ?=
COUPLING_BASE ?=
SUPPRESSION_BASE ?=
LAYERS_BASE ?=
DESIGN_BASE ?= --base-ref origin/main
DESIGN_VERB ?= check
GOAL_BASE ?=

check-oo:
	uv run oo-ratchet oo check $(SRC) $(OO_BASE)
update-oo:
	uv run oo-ratchet oo update $(SRC) $(OO_BASE)
check-coupling:
	uv run oo-ratchet coupling check $(SRC) $(COUPLING_BASE)
check-suppressions:
	uv run oo-ratchet suppressions check $(SRC) $(SUPPRESSION_BASE)
check-layers:
	uv run oo-ratchet layers check $(SRC) $(LAYERS_BASE)
check-design:
	uv run oo-ratchet design $(DESIGN_VERB) $(SRC) $(DESIGN_BASE)
check-goal:
	uv run oo-ratchet goal show $(SRC) $(GOAL_BASE)
```

Locally, `make check-oo` compares your working tree with the merge base of
`origin/main` and `HEAD`. To check a branch exactly as CI does, pass the
merge-base SHA:

```bash
make check-oo OO_BASE="--base-ref $(git merge-base origin/main HEAD) --require-base"
```

`oo-ratchet <gate> -h` lists each gate's verbs, and
`oo-ratchet <gate> <verb> -h` lists that verb's options.

## CI Workflow

The checkout needs full history, because the gates read the baseline at the
merge base. On a pull request, pass the merge-base SHA. After the merge, on
`main`, compare with the previous commit and add `--tripwire`. This step list
is modelled on this repository's own workflow (`.github/workflows/ci.yml`),
which also runs `make lint type test` and lets `release/*` branches pass the OO
gate without an improvement by adding `--allow-no-improvement`:

```yaml
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Ratchets (PR)
        if: github.event_name == 'pull_request'
        env:
          BASE_REF: ${{ github.base_ref }}
        run: |
          git fetch --no-tags origin "${BASE_REF}"
          BASE="$(git merge-base "origin/${BASE_REF}" HEAD)"
          make check-oo OO_BASE="--base-ref ${BASE} --require-base"
          make check-coupling COUPLING_BASE="--base-ref ${BASE} --require-base"
          make check-suppressions SUPPRESSION_BASE="--base-ref ${BASE} --require-base"
          make check-layers LAYERS_BASE="--base-ref ${BASE} --require-base"
          make check-design DESIGN_BASE="--base-ref ${BASE}" DESIGN_VERB=diff
          make check-goal GOAL_BASE="--base-ref ${BASE}"
      - name: Ratchets (main)
        if: github.event_name == 'push'
        run: |
          make check-oo OO_BASE="--base-ref HEAD~1 --require-base --allow-no-improvement --tripwire"
          make check-coupling COUPLING_BASE="--base-ref HEAD~1 --require-base --tripwire"
          make check-suppressions SUPPRESSION_BASE="--base-ref HEAD~1 --require-base --tripwire"
          make check-layers LAYERS_BASE="--base-ref HEAD~1 --require-base --tripwire"
          make check-design DESIGN_BASE="--base-ref HEAD~1" DESIGN_VERB=diff
          make check-goal GOAL_BASE="--base-ref HEAD~1"
```

Add the `check-goal` lines once the repository declares its goal tables
([Goal Targets](#goal-targets)); without one `goal show` exits 2. `goal show`
exits 1 only when an `enforce` goal target is not met and 2 on bad input;
`make check-goal` fails on either but reports make's own status, so a script
that needs the exact code runs `oo-ratchet goal show` itself. With
`--base-ref` it warns when a change loosened the goal, and the warning does
not fail the step: a reviewer reads it. Add `--fail-on-loosened` to `GOAL_BASE`
to make it fail instead ([Goal Guard](#goal-guard-goal-show---base-ref-ref)).

`DESIGN_VERB=diff` runs `design diff` instead of `design check`, so the design
step only reports. Use it in the adoption change and its `main` run, as step 5
explains. In the next change delete `DESIGN_VERB=diff` from both lines, so the
Makefile default `check` applies and added gate-capable findings fail the
check.

On `main` the `oo` gate also takes `--allow-no-improvement`, which waives the
must-improve rule but still rejects regressions. On a pull request this
repository passes that option only for `release/*` and `post-release/*`
branches.

## Where State Files Live

All state files sit in `.punt-labs/oo-ratchet/` under the repository root; the
project root holds none. Commit them with the code change that causes them. An
older version kept them in the root as `.oo-baseline.json` and the like: the
next run of any gate moves them, and a pull request that holds the move
still passes against a base commit that has the old names.

| Gate | Baseline | Audit log |
|------|----------|-----------|
| `oo` | `.punt-labs/oo-ratchet/oo-baseline.json` | `.punt-labs/oo-ratchet/oo-audit.jsonl` |
| `coupling` | `.punt-labs/oo-ratchet/coupling-baseline.json` | `.punt-labs/oo-ratchet/coupling-audit.jsonl` |
| `suppressions` | `.punt-labs/oo-ratchet/suppression-baseline.json` | `.punt-labs/oo-ratchet/suppression-audit.jsonl` |
| `layers` | `.punt-labs/oo-ratchet/layers-baseline.json` | `.punt-labs/oo-ratchet/layers-audit.jsonl` |
| `design` | none | none |

`suppressions` can also write `.punt-labs/oo-ratchet/suppression-relax.json`, the list of waivers
for the current change. The file formats are in
[Baseline and Audit Formats](REFERENCE.md#baseline-and-audit-formats).

Each run also writes a log under `~/.punt-labs/oo-ratchet/`. See
[Diagnostics and Usage Telemetry](REFERENCE.md#diagnostics-and-usage-telemetry).

## Upgrading

No baseline reset is needed after an upgrade. A metric the old baseline lacks
is compared with the file as it was at the base commit. A touched file that is
over a target must still improve something, as always.

So a metric your change did not move is neither a regression nor an
improvement, one it made worse is `REGRESSED`, and one it made better counts.
`oo check` still asks you to record a touched file: run `update`, which writes
the new metric into that file's row. A row of an untouched file gets it when
the file is next touched.

A renamed or moved file is compared with the file under its old name, wherever
it was, when git reports the move as a rename.

Three cases differ:

- When the base commit has no such file, the missing metric is judged by its
  target. The report says "not in the base tree". No waiver covers it: bring
  the file within the target.
- When that file cannot be read or parsed at the base, the gate cannot score it
  and exits 2. Another file's problem at the base does not stop the run.
- When no base commit resolves, `relax` and `rebaseline --file` refuse a row
  that lacks a metric. Fetch `origin/main`.

To score the base, the gate checks the base commit out in a temporary
directory. That runs the repository's `post-checkout` hook.

This covers a metric the old baseline lacks. When a release changes how an
existing metric is counted, its release notes say what to do.

## Changing a Baseline Later

`update` only records scores that are no worse than the base. When a worse
score is the right call, use one of the audited commands. Each one writes an
audit row.

```bash
uv run oo-ratchet oo relax src/pkg/ --file src/pkg/model.py --justify "Required API change" --source PL-123
```

```bash
uv run oo-ratchet coupling rebaseline src/pkg/ --file src/pkg/model.py --reason "Required API change"
```

```bash
uv run oo-ratchet suppressions rebaseline src/pkg/ --reason "Counter changed in an upgrade"
```

`relax --file PATH` waives the worse scores of that one file. `rebaseline --file PATH` records the
named files unless a metric is both over its target and worse than before;
repeat `--file` for more files. An OO number that meets its target is never
worse than before, so `oo rebaseline --file` has no worse score to accept; a
worse OO score is over its target and needs `oo relax`. `suppressions rebaseline` resets the
suppression total, the one write that may record a total `check` fails against the same base. `oo rebaseline` and
`coupling rebaseline` without `--file` reset every row of the source tree
they are given. Every `rebaseline` takes `--reason`; leaving it out is a usage error
(exit 2), and a blank reason is refused with exit 2 (`rebaseline requires a
non-blank --reason TEXT` on stderr). A baselined
file outside the source you name keeps its row, and the report says how many
rows it kept. `coupling rebaseline` takes a whole package, not part of one. Writes
refuse under `GITHUB_ACTIONS=true` without
`--allow-ci-write`. The rules for each are in
[Updating and Making Exceptions](REFERENCE.md#updating-and-making-exceptions).

## A Strong Configuration

A strong configuration lets no change make the code worse unnoticed, and
records every exception. It is where the steps above end. This repository
runs this configuration on itself (`pyproject.toml`, `Makefile` and
`.github/workflows/ci.yml`).

**Every gate is on and enforcing.** All four baselines (`oo`, `coupling`,
`suppressions`, `layers`) are committed in `.punt-labs/oo-ratchet/`, and no
gate table sets `mode = "advise"`; `enforce` is the default. `design check`
runs on every pull request.

**The ring table covers every module.** The fixed four-ring form names each
module's ring, `layers check` reports no unassigned module or empty ring, and
the layers baseline only shrinks, ideally to empty.

**The goal names every check. Tightening is reviewed, not enforced.**

```toml
[tool.oo-ratchet.goal.layers]
mode = "enforce"
allow = 0

[tool.oo-ratchet.goal.design]
mode = "advise"
allow = 0          # set to today's gap count from goal show, then lower it

[tool.oo-ratchet.goal.design-advisory]
allow = 0

[tool.oo-ratchet.goal.oo]
mode = "advise"
allow = 0

[tool.oo-ratchet.goal.coupling]
mode = "advise"
allow = 0

[tool.oo-ratchet.goal.suppressions]
mode = "advise"
allow = 0

[tool.oo-ratchet.goal.suppressions.accept]
"tests/*" = ["S101"]   # only ignores you keep on purpose
```

Start each `allow` at the gap count `goal show` reports, and lower it in the
same change that removes gaps. `layers` is enforced at 0 once the layers
baseline is empty.

**Defaults are kept.** No `[tool.oo-ratchet.coupling.caps]` row, or one only
for a named wiring file with its reason in the pull request; the default
`stateless-values = "dataclass"`; the default `trade-cap`.

**CI compares against the right base and fails closed.**

- The checkout has full history (`fetch-depth: 0`).
- On a pull request every baseline gate gets the merge-base SHA and
  `--require-base`, `design check` and `goal show` get `--base-ref` with the
  same SHA.
- On `main` each baseline gate compares with `HEAD~1` with
  `--require-base --tripwire`; `design check` and `goal show` get
  `--base-ref HEAD~1`.
- `--allow-no-improvement` is passed only on `main` and on `release/*` and
  `post-release/*` branches.
- CI never passes `--allow-ci-write`: baselines change in reviewed commits,
  not in CI.

See [CI Workflow](#ci-workflow) for the steps.

**Exceptions are rare and audited.** `relax` and `rebaseline` each write an
audit row with its reason, and the `--source` reference when one is given
(`suppressions relax` takes none); the audit logs read as a short list of
deliberate decisions.

These settings weaken the configuration; each one is a decision to record in
the pull request that makes it:

| Setting | What it gives up |
|---------|------------------|
| `mode = "advise"` on a gate | a measured regression no longer fails `check` |
| a `caps` row | that file's limit rises; for `efferent_coupling` its imports may grow to the cap, and for `max_lcom` or `avg_lcom` its cohesion score may rise to it |
| `stateless-values = "any"` | classes that store no private state are no longer scored for cohesion |
| a raised goal `allow`, a removed goal table, `enforce` turned to `advise` | the goal moves toward the code; `goal show --base-ref` warns about each |
| `--allow-no-improvement` on every pull request | the must-improve rule of `oo` is gone; only regressions fail |
| `design diff` left in CI after adoption | added gate-capable findings no longer fail |
| no `--require-base` | a run that finds neither a base nor a baseline in the tree passes as a first adoption, comparing nothing |
