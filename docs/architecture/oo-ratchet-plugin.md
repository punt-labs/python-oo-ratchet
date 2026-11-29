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

`allowed-tools` grants `oo-ratchet`, local git (read, add, commit, restore,
revert), `make` and `uv run` for the repository's own checks, and the file
tools. It grants no `git push`, no `gh`, and no pull request tool. The command
text never asks for a pull request.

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
