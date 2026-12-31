# oo-ratchet

> Quality gates for Python code that fail when a change makes it worse.

[![License](https://img.shields.io/github/license/punt-labs/python-oo-ratchet)](https://github.com/punt-labs/python-oo-ratchet/blob/main/LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/punt-labs/python-oo-ratchet/ci.yml?label=CI)](https://github.com/punt-labs/python-oo-ratchet/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/punt-oo-ratchet)](https://pypi.org/project/punt-oo-ratchet/)
[![Python](https://img.shields.io/pypi/pyversions/punt-oo-ratchet)](https://pypi.org/project/punt-oo-ratchet/)

`oo-ratchet` is a command line tool that runs quality checks over a Python
package. Most of them are ratchets: a ratchet compares the code with a
baseline recorded earlier and fails if quality got worse. A baseline is a
JSON file, committed to the repository, that holds the scores of each file.
The tool is the shared copy of gates that vox, quarry, lux and z-spec each
used to keep in their own `tools/` directory.

## Quick Start

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/python-oo-ratchet/1d2701e/install.sh | sh
```

The URL pins a commit, so the script cannot change after you read it. It gets
`uv` and the Python the badge shows when missing, installs the CLI and its
Claude Code plugin, and runs `oo-ratchet doctor`. For the CLI alone, pipe it to
`sh -s -- --no-plugin` or `OO_RATCHET_NO_PLUGIN=1 sh`; `oo-ratchet install`
adds the plugin later and `oo-ratchet uninstall` removes it.

<details>
<summary>Manual install (if you already have uv)</summary>

```bash
uv tool install punt-oo-ratchet
```

```bash
oo-ratchet install
```

```bash
oo-ratchet doctor
```

For CI, pin it in one project with `uv add --dev punt-oo-ratchet` and call it
through `uv run`, as the examples below do.

</details>

<details>
<summary>Verify before running: stop if the download fails, and compare the hash with one you trust</summary>

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/python-oo-ratchet/1d2701e/install.sh -o install.sh
```

```bash
shasum -a 256 install.sh
```

```bash
cat install.sh
```

```bash
sh install.sh
```

</details>

## Features

- **OO metrics** --- scores encapsulation, parameters, complexity and module size; a touched file may not get worse, and one must improve unless all are at target
- **Coupling and cohesion** --- counts imports between modules, import
  cycles and how little the methods of a class share their fields, and fails
  on any regression; a file's import count may rise up to its limit
- **Suppression count** --- counts `noqa`, `type: ignore`, `pylint: disable`
  and `pyright: ignore` comments and fails when the total rises
- **Layer rules** --- checks that modules import only from their own layer or
  one nearer the core; the violation baseline grows only by reviewed change
- **Design check** --- reports [named code smells](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/DESIGN.md#code-smell-coverage) from Fowler's catalogue;
  `design check` fails a change that adds a finding of one of twelve reliable rules
- **Audited exceptions** --- loosening a baseline needs a named command and
  leaves a row in an audit log
- **Fails closed** --- an unreadable baseline, a git error or an unresolvable
  base commit fails the run

## What It Looks Like

A branch adds a class with an explicit `__init__` and one `noqa` comment. The
`oo` gate reports the regressions and exits 1. Rows for metrics that passed
are left out here:

```text
$ oo-ratchet oo check src/shop/ --base-ref origin/main --require-base
File                                     Metric                       Baseline    Current    Delta     Status
------------------------------------------------------------------------------------------------------------
src/shop/application/checkout.py         encapsulation_ratio             1.000      0.000   -1.000  REGRESSED
src/shop/application/checkout.py         init_violations                 0.000      1.000   +1.000  REGRESSED
src/shop/application/checkout.py         public_attr_violations          0.000      1.000   +1.000  REGRESSED
FAIL: baseline out of date -- run make update-oo: src/shop/application/checkout.py
FAIL: regression detected
  src/shop/application/checkout.py: encapsulation_ratio
  src/shop/application/checkout.py: init_violations
  src/shop/application/checkout.py: public_attr_violations
FAIL: no metric improved on any touched file
```

The `suppressions` gate fails on the same branch:

```text
$ oo-ratchet suppressions check src/shop/ --base-ref origin/main --require-base
Baseline total: 0
Current total:  1

FAIL: suppression count increased by 1 (after waivers)

Files with new or increased, unwaived suppressions:
  src/shop/application/checkout.py: +1 unwaived (0 -> 1)
```

## Commands

Run `oo-ratchet <gate> <verb> [<package-dir>] [options]`. The package directory
is the folder that holds `__init__.py`; without one, a gate uses the configured
`roots`, or finds the project's package under `src/`.

| Gate | What it does | Verbs |
|------|--------------|-------|
| `oo` | Must-improve: no metric regresses on a touched file and at least one improves, unless every touched file already meets every target | `show [--per-file]`, `check`, `update`, `reconcile`, `audit`, `relax --file F --justify T`, `rebaseline [--file F]... --reason T`, `log` |
| `coupling` | Regression-only: cycles and public names must not get worse, nor an import count or a cohesion score past its limit | `show [--per-file]`, `check`, `update`, `relax --file F --justify T`, `rebaseline [--file F]... --reason T`, `log` |
| `suppressions` | Regression-only: the total of lint and type-ignore comments must not rise | `show [--per-file]`, `check`, `update`, `rebaseline --reason T`, `relax --file F --justify T`, `log` |
| `layers` | A baseline of imports that break the layer rules; it shrinks, except through a reviewed `--allow-config-change` | `show`, `check`, `update`, `suggest` |
| `design` | Advisory report of design smells; only `check` exits 1 | `list`, `diff --base-ref REF`, `check --base-ref REF`, each with `--layers FILE` |
| `goal` | How far the package is from the target in `[tool.oo-ratchet.goal]`, and how it moved over a session | `show [--base-ref REF [--fail-on-loosened]]`, `summary [--since SHA]`, `propose`, `guide` |

`show` writes nothing; `check` compares the code with the baseline and exits 1
on failure; `update` records the current scores and refuses a regression. Options:

- `--base-ref REF --require-base` compares against a git commit and fails if
  it cannot be found. In a pull request, pass the merge-base commit.
- `--tripwire` (on `check`) is for the run after a merge to `main`. The one
  adoption merge, which adds the first baseline, passes.
- `--namespace NAME` scans several directories as one package.
- `--json`, `-v` and `-q` go before the gate or after the verb. Under `--json`
  stdout holds one JSON value; a failure is `{"error": ...}`.

Exit 0 passes, 1 fails a check, 2 is a usage or input error. A gate without a verb (`oo-ratchet oo`) exits 2 and names its verbs.

A gate runs in `enforce` mode unless its table says otherwise. With `mode = "advise"` in `[tool.oo-ratchet.oo]`,
`coupling`, `suppressions` or `layers`, `check` exits 0 on a measured failure and still exits 1 when it
could not decide (an unresolvable base, a corrupt baseline). The mode on the base commit binds, so a
change cannot turn its own gate off. Any other mode value exits 2.

### Goal: Summary and Guide

`oo-ratchet goal summary [SRC] [--since SHA]` measures every goal target at `SHA` and at each later commit
in a throwaway checkout and prints how the gap counts moved, writing nothing. Details:
[Goal Summary and Guide](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md#goal-summary-and-guide).

### Goal: The Goalpost Guard

`oo-ratchet goal show SRC --base-ref REF` compares the goal tables at the merge
base of `REF` and `HEAD` with the work tree and prints
`WARNING: target changed since <sha>: allow rose: suppressions 0 -> 3` when an
`allow` rose, a target was removed, `enforce` became `advise`, a `design`
target stopped counting a rule, an `accept` or `reviewed` list grew, or `trade-cap` rose. `--json` adds
`target_changed`. It is a warning, and the exit code does not change, unless you
add `--fail-on-loosened`: then it exits 1. An unresolvable `REF` exits 2. Details:
[Goal Guard](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md#goal-guard-goal-show---base-ref-ref).

### Goal: The Advisor

`oo-ratchet goal propose SRC` asks a language model what to do next. It sees
every finding, even those within an allowance, and chooses the next step or few
steps, large structure first, then plans them with the source open; not a full
plan, with a guessed (never checked) score impact. `--cause ID` plans one cause. Without it, the advisor also reviews Mysterious Name, Comments, and Alternative Classes with Different Interfaces, three smells that need a reader. A scan shortlists the places and the smell review is sent only those; `--shortlist` lists them with no key or model.
It writes no file; it sends source only with `OPENAI_API_KEY` set. [Goal Advisor](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md#goal-advisor-goal-propose).

### Claude Code Plugin

The installer adds the plugin: slash commands, `/oo-ratchet:enable` and `/oo-ratchet:disable` among them, from `/oo-ratchet:setup` to the `/oo-ratchet:improve` loop (`oo-ratchet goal guide` prints
its instructions); see the [plugin guide](https://github.com/punt-labs/python-oo-ratchet/blob/main/plugin/README.md).

A ring is a named layer of the package: `entry`, `adapters`, `application` or
`domain`. `design diff --base-ref REF` scans the code at the merge base and again at the
working tree, then reports which findings were added or removed.
`oo-ratchet <gate> -h` lists a gate's verbs; `oo-ratchet <gate> <verb> -h` lists every option. `oo-ratchet --install-completion` adds shell completion; `--show-completion` prints it. `oo-ratchet enable` adds a guide for coding agents to your checkout (`--scope project`: to the repository, for everyone), and `disable` removes it ([details](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md#enabling-oo-ratchet-in-a-repository)).

## Setup

`/oo-ratchet:setup` does a repository's first run: the layers table, the first baselines, the goal tables, and the agent guide with its permission rules and plugin. By hand, record today's scores as the first baseline:

```bash
uv run oo-ratchet oo update src/pkg/
```

Commit `.punt-labs/oo-ratchet/oo-baseline.json` and merge it to `main`. `check` then compares a branch with
the merge base of `origin/main` and `HEAD`, so it needs that baseline on a fetched `origin/main`:

```bash
uv run oo-ratchet oo check src/pkg/
```

[Configuring a Repo](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md) covers the rest: gates and
their order, settings, [a repository with several packages](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md#a-repository-with-several-packages), layer rules, `Makefile` targets, CI, and
[what a strong configuration looks like](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md#a-strong-configuration).

## Documentation

[Configuring a Repo](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/CONFIGURING.md) |
[Reference](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/REFERENCE.md) |
[Layers Gate](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/LAYERS.md) |
[Design Check](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/DESIGN.md) |
[Formal Model](https://github.com/punt-labs/python-oo-ratchet/blob/main/docs/ratchet.tex) |
[Policy](https://github.com/punt-labs/punt-kit/blob/main/lang-rules/python/python-oo-adoption.md) |
[Contributing](https://github.com/punt-labs/python-oo-ratchet/blob/main/CONTRIBUTING.md) |
[Changelog](https://github.com/punt-labs/python-oo-ratchet/blob/main/CHANGELOG.md)

## License

MIT
