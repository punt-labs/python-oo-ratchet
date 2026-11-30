# The oo-ratchet Claude Code plugin

`plugin/` holds a Claude Code plugin named `oo-ratchet` in releases and
`oo-ratchet-dev` in the working tree. It ships one slash command,
`/oo-ratchet:improve` (`/oo-ratchet-dev:improve-dev` in the tree), and nothing
else. Goal mode's design
(`goal-mode-design.md`, Design 5) fixes the command; this file records the
layout and why.

## Layout

```text
plugin/
├── .claude-plugin/plugin.json   manifest
├── commands/improve.md          the /oo-ratchet:improve command
├── commands/improve-dev.md      its dev twin, removed from the tagged commit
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

## The command

`improve.md` is a thin wrapper. It tells the agent to run
`oo-ratchet goal guide` and follow the printed text, which is
`src/oo_ratchet/goal/improve.md`. The instructions therefore change with the
installed version. `--rounds N` caps how many causes get worked; without it the
agent asks the person how many.

`allowed-tools` limits which commands run without a prompt. It grants:

- `oo-ratchet goal` and its arguments (`show`, `summary`, `guide`), and no other
  `oo-ratchet` gate, so `oo-ratchet oo --rebaseline`, `--relax` and `--update`,
  which rewrite baseline and audit files, are not pre-approved.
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
tables in `pyproject.toml` or the `.oo-*.json` files. `git commit --amend` and
`--no-verify`, and `git diff` or `git log` with `--output=FILE`, are inside the
granted prefixes. The controls for those are the rules in the guide
(`oo-ratchet goal guide`) and the goalpost guard planned in Unit 15. The command
text never asks for a pull request. `tests/test_plugin_layout.py` parses each
entry against this list, and parses the frontmatter strictly (single-line
`key: value` scalars only) so that no tool can hide on a continuation line.

## Version and dev variant

`plugin.json` `version` equals `pyproject.toml` `version`; a release bumps both
(`tests/test_plugin_layout.py` fails when they differ). The manifest name is
`oo-ratchet-dev` in the tree, so `claude --plugin-dir plugin` loads
`/oo-ratchet-dev:improve-dev` beside a marketplace `/oo-ratchet:improve`
(`plugins.md`, "Dev/Prod Namespace Isolation"). `improve-dev.md` is `improve.md`
with a `[dev]` description and one added rule: the dev command runs the
`oo-ratchet` on the PATH, which must be an editable install of the checkout
(`uv tool install --editable .`), the case `plugins.md` allows to call the binary
by name. At release `scripts/release-plugin.sh` swaps the name to `oo-ratchet`
and removes `improve-dev.md` from the tagged commit, and
`scripts/restore-dev-plugin.sh` brings both back on `main`. Both scripts are
punt-kit's, copied verbatim; `tests/test_release_scripts.py` runs them against a
throwaway git repository.

## Marketplace entry

The marketplace catalog lives in the `claude-plugins` repository, outside this
one, and names this repository with `git-subdir`, `path: plugin` and a release
tag as `ref`. That entry is added when the first release carrying `plugin/` is
tagged. It is not part of this repository.
