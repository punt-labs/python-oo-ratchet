# The oo-ratchet Claude Code plugin

`plugin/` holds a Claude Code plugin named `oo-ratchet` in releases and
`oo-ratchet-dev` in the working tree. It ships the slash commands `setup`,
`check`, `status`, `summary`, `update`, `goal`, `advise` and `improve`
(`/oo-ratchet:improve` in a release, `/oo-ratchet-dev:improve-dev` in the tree),
and nothing else. Goal mode's design
(`goal-mode-design.md`, Design 5) fixes the command; this file records the
layout and why.

## Layout

```text
plugin/
├── .claude-plugin/plugin.json   manifest
├── commands/<name>.md           one file per slash command
├── commands/<name>-dev.md       each one's dev twin, removed from the tagged commit
├── README.md                    plugin-user readme
└── LICENSE                      copy of the repository LICENSE
```

| Choice | Standard (punt-kit `standards/`) |
|--------|----------------------------------|
| Plugin content in a top-level `plugin/`, manifest inside it | `plugins.md`, "Plugin Directory Layout" |
| `plugin.json` has `name`, `description`, `version`, `author` (org `Punt Labs`) | `plugins.md`, "plugin.json" |
| `name` is `oo-ratchet`, the CLI name, in the tagged commit and `oo-ratchet-dev` in the tree; the command file `improve.md` resolves to `/oo-ratchet:improve` | `naming.md`, "Other Components"; `plugins.md`, "Dev/Prod Namespace Isolation" |
| `commands/*.md` with `allowed-tools` listing only what the command uses | `plugins.md`, "Command and Skill Frontmatter" |
| No `mcpServers`: oo-ratchet has no MCP server | `plugins.md`, "MCP Server Declaration" |
| The CLI is a separate PyPI artifact (`punt-oo-ratchet`); the plugin does not ship it | `plugins.md`, "Python and Go projects: same layout" |

The plugin is not in the wheel. The wheel contains only `src/oo_ratchet/`
(`[tool.uv.build-backend] module-name`), and `plugin/` sits beside `src/`. The
marketplace delivers it by a `git-subdir` source with `path: plugin`.

## The commands

Each command wraps one verb of the CLI and shows what it printed. Typing a
command is the consent to run it, so none asks first; the one external call, the
advisor's, is `advise` and `improve`, and it also needs the key variable.

| Command | Runs | Pre-approved `oo-ratchet` prefixes | Writes |
|---------|------|------------------------------------|--------|
| `setup` | `layers suggest`, the first `update` of each gate, the goal tables | `layers suggest`, each gate's `update`, `goal show` | `pyproject.toml`, the state directory |
| `check` | each gate's `check --base-ref SHA --require-base`, then `design check --base-ref SHA`, then `goal show --base-ref SHA`, as CI does | each gate's `check`, `design check`, `goal show` | nothing |
| `status` | `goal show` | `goal show` | nothing |
| `summary` | `goal summary [--since SHA]` | `goal summary` | nothing |
| `update` | each gate's `update` | each gate's `update` | the state directory |
| `goal` | `goal show`, then an edit of one goal table | `goal show` | `pyproject.toml` |
| `advise` | `goal propose`, with `--cause ID`, `--dry-run-prompt` and `--shortlist` passed through as typed | `goal propose` | nothing |
| `improve` | `goal guide`, then the loop it prints | `goal`, each gate's `update` | source, tests, baselines, commits |

`tests/plugin/test_layout.py` pins each command's `allowed-tools` exactly, and
refuses any prefix that could reach `relax` or `rebaseline`: no command can
loosen a gate. Only `setup`, `update` and `improve` may carry a gate's `update`. Every `oo-ratchet` command a body names must exist, with
flags the verb has.

`oo-ratchet doctor` checks the install, and `install.sh` (punt-kit's hybrid
layout) installs the CLI, registers the plugin from the marketplace and runs it.
`tests/scripts/test_install.py` runs the script against stub `uv` and `claude`.

## The improve loop

`improve.md` is a thin wrapper. It tells the agent to run
`oo-ratchet goal guide` and follow the printed text, which is
`src/oo_ratchet/goal/improve.md`. The instructions therefore change with the
installed version. `--rounds N` caps how many causes get worked; without it the
run is one round. Each round first asks the advisor
(`oo-ratchet goal propose`) and takes the first step of its plan; if the advisor
exits 2 or 1 it takes the first fix of the ranking (`goal show --next 3`). It
says in one line which of the two chose the cause. The plan's predicted impact is
a guess and is never proved before the work. The advisor only plans: a step that
would break a rule is skipped.

`allowed-tools` limits which commands run without a prompt. It grants:

- `oo-ratchet goal` and its verbs (`show`, `summary`, `propose`, `guide`), and each
  gate's `update`, which records an improvement and refuses anything worse.
  `rebaseline` and `relax` are not pre-approved.
- The git subcommands `rev-parse`, `status`, `diff`, `log`, `add` and `commit`,
  and `git restore --` followed by paths. `git restore --source=REV` is not
  granted: it is one route by which old content could be written over the goal
  tables or a baseline, and that route is closed.
- The exact commands `make check`, `make lint`, `make test` and `make type`,
  with no trailing arguments, because arguments such as `LINTER=...` or
  `--eval=...` run other commands.
- The file tools `Read`, `Edit`, `Write`, `Glob` and `Grep`.

It grants no `git push`, `git remote`, `git config` or `git reset`, no `gh`, no
MCP tool, and none of `uv run`, `make` with free arguments, a shell or `env`. A
repository whose checks run another way approves that command at the prompt.

It does not stop everything. A command allowlist cannot restrict `Edit` and
`Write` by path, so the agent can still change the `[tool.oo-ratchet.goal]`
tables in `pyproject.toml` or the files in `.punt-labs/oo-ratchet/`. `git commit --amend` and
`--no-verify`, and `git diff` or `git log` with `--output=FILE`, are inside the
granted prefixes. The controls for those are the rules in the guide
(`oo-ratchet goal guide`) and the goalpost guard (`goal show --base-ref`). The command
text never asks for a pull request. `tests/plugin/test_layout.py` parses each
entry against this list, and parses the frontmatter strictly (single-line
`key: value` scalars only) so that no tool can hide on a continuation line.

## Defaults

A command asks the person only for what it cannot work out itself. Every
other input has a default, and an argument the person passes overrides it.

- **A default is used, and said.** `--rounds` is 1. With `roots` and
  `namespace` under `[tool.oo-ratchet]`, `SRC` is left out and the CLI scans every
  root. Otherwise it is the directory the `Makefile` passes to `oo-ratchet`
  (`setup` skips this), or the package under `src/` named like the `[project]`
  name, or the only code there. The command says in one line what it chose.
- **One working directory.** Each command runs its `oo-ratchet` and `git` calls
  from the root of the checkout holding the source, or from the directory of the
  `pyproject.toml` that declares `roots`.
- **A command asks only when guessing is costly and no default exists.** The one
  case today: `setup` with several packages, none named like the project.
- **A bad value is not a reason to stop.** A malformed `--rounds` is 1.
- **A missing base branch is fetched.** `check` and `update` (for `main`, or the
  branch `--base` names) and `summary` run `git fetch` (the person approves it
  when prompted) and try once more, rather than telling the person to type it.
- **A detached HEAD runs the stricter gate.** `check` skips the release waiver
  and says so.

`tests/plugin/test_layout.py` fails if a command says to ask for a source
directory it can find, or hands a fetch back to the person.

## Version and dev variant

`plugin.json` `version` equals `pyproject.toml` `version`; a release bumps both
(`tests/plugin/test_layout.py` fails when they differ). The manifest name is
`oo-ratchet-dev` in the tree, so `claude --plugin-dir plugin` loads
`/oo-ratchet-dev:improve-dev` beside a marketplace `/oo-ratchet:improve`
(`plugins.md`, "Dev/Prod Namespace Isolation"). Each `-dev` command is its
production command with a `[dev]` description and one added rule: the dev command runs the
`oo-ratchet` on the PATH, which must be an editable install of the checkout
(`uv tool install --editable .`), the case `plugins.md` allows to call the binary
by name. At release `scripts/release-plugin.sh` swaps the name to `oo-ratchet`
and removes the `-dev` files from the tagged commit, and
`scripts/restore-dev-plugin.sh` brings them back on `main`. Both scripts are
punt-kit's, copied verbatim; `tests/scripts/test_release_plugin.py` runs them against a
throwaway git repository.

## Marketplace entry

The marketplace catalog lives in the `claude-plugins` repository, outside this
one, and names this repository with `git-subdir`, `path: plugin` and a release
tag as `ref`; each release updates it. It is not part of this repository.
