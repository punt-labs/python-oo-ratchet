# The oo-ratchet Claude Code plugin

`plugin/` holds a Claude Code plugin named `oo-ratchet`. It ships one slash
command, `/oo-ratchet:improve`, and nothing else. Goal mode's design
(`goal-mode-design.md`, Design 5) fixes the command; this file records the
layout and why.

## Layout

```text
plugin/
├── .claude-plugin/plugin.json   manifest
├── commands/improve.md          the /oo-ratchet:improve command
├── README.md                    plugin-user readme
└── LICENSE                      copy of the repository LICENSE
```

| Choice | Standard (punt-kit `standards/`) |
|--------|----------------------------------|
| Plugin content in a top-level `plugin/`, manifest inside it | `plugins.md`, "Plugin Directory Layout" |
| `plugin.json` has `name`, `description`, `version`, `author` (org `Punt Labs`) | `plugins.md`, "plugin.json" |
| `name` is `oo-ratchet`, the CLI name; the command file `improve.md` resolves to `/oo-ratchet:improve` | `naming.md`, "Other Components" |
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

`allowed-tools` is an exact allowlist: `oo-ratchet`; the git subcommands
`rev-parse`, `status`, `diff`, `log`, `add` and `commit`, and `git restore --`
only in its `-- PATH` form (it restores from the index and discards a round's
uncommitted edits; `--source=REV` and `--staged` are not granted, because
`--source` can write old content over the goal tables or a baseline); the
repository's checks as `make check`, `make lint`, `make test` and `make type`;
and the file tools `Read`, `Edit`, `Write`, `Glob`, `Grep`. It grants no wrapper
that runs arbitrary commands (`uv run`, `make` without a target, a shell,
`env`), no `git push`, `git remote`, `git config` or `git reset`, no `gh`, and
no MCP tool. A repository whose checks run another way approves that command at
the prompt. The command text never asks for a pull request.
`tests/test_plugin_layout.py` parses each entry against this allowlist.

## Version and dev variant

`plugin.json` `version` equals `pyproject.toml` `version`; a release bumps both
(`tests/test_plugin_layout.py` fails when they differ). The manifest name is
`oo-ratchet` in the tree. The `-dev` name swap (`plugins.md`, "Dev/Prod
Namespace Isolation") is not used: the command runs the installed `oo-ratchet`
binary, so a `-dev` copy would run the same command. Test the working tree with
`claude --plugin-dir plugin`.

## Marketplace entry

The marketplace catalog lives in the `claude-plugins` repository, outside this
one, and names this repository with `git-subdir`, `path: plugin` and a release
tag as `ref`. That entry is added when the first release carrying `plugin/` is
tagged. It is not part of this repository.
