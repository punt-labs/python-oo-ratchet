# oo-ratchet plugin for Claude Code

Slash commands that run the `oo-ratchet` CLI for you. Typing a command is
the consent to run it. Each command wraps one verb of the CLI and shows what it
printed.

| Command | What it does | Writes files |
|---------|--------------|--------------|
| `/oo-ratchet:setup [SRC]` | A repository's first run: the layer table from `layers suggest`, the first baselines in `.punt-labs/oo-ratchet/`, the goal tables, and the agent guide, permission rules and plugin from `enable --scope project` | `pyproject.toml`, `.punt-labs/oo-ratchet/`, `CLAUDE.md`, `.claude/settings.json` |
| `/oo-ratchet:enable [--scope local\|project] [--refresh \| --clear-opt-out]` | `enable`: the agent guide, the permission rules and the plugin, for you or for the project | `.punt-labs/`, `CLAUDE.md` or `CLAUDE.local.md`, `.claude/` settings |
| `/oo-ratchet:disable [--scope local\|project] [--opt-out]` | `disable`: undoes `enable`; `--opt-out` records that the project does not want it | the same files |
| `/oo-ratchet:check [SRC] [--base BRANCH]` | Runs the gates and then `goal show` as CI runs them, against the commit where the branch left `main` (or `BRANCH`) | no |
| `/oo-ratchet:status [SRC] [--all \| --next N \| --cause ID]` | `goal show`: how far the package is from its goal, and the next fixes | no |
| `/oo-ratchet:summary [SRC] [--since SHA]` | `goal summary`: what moved against the goal since a commit | no |
| `/oo-ratchet:update [SRC] [--base BRANCH]` | Refreshes the baselines after a change; it only tightens | `.punt-labs/oo-ratchet/` |
| `/oo-ratchet:goal [SRC] [CHECK allow N \| CHECK mode enforce]` | Shows the goal targets, or tightens one in `pyproject.toml`; it never raises an allowance | `pyproject.toml` |
| `/oo-ratchet:advise [SRC] [--cause ID] [--dry-run-prompt] [--shortlist]` | `goal propose`: the advisor says what to do next and predicts the impact, and reviews three code smells that need a reader; `--shortlist` lists the places it would review and sends nothing; it changes nothing | no |
| `/oo-ratchet:improve [SRC] [--rounds N]` | The loop: each round asks the advisor, makes one fix, checks it and commits it | source, tests, one commit per round |

`improve` runs `oo-ratchet goal guide` and follows what it prints, so the loop
always matches the installed `oo-ratchet`. Each round it asks the advisor
(`goal propose`) and says so; if the advisor has no key or no plan it takes the
first fix of the ranking (`goal show`) and says that instead. No command can
loosen a gate: none runs a relax or a rebaseline.

The plugin ships only the commands. It needs the `oo-ratchet` CLI on the PATH,
at a release with the noun-verb commands (`oo-ratchet oo check`), and the
advisor needs `OPENAI_API_KEY`. Install the CLI, register the plugin, then let
`oo-ratchet doctor` check both:

```bash
uv tool install punt-oo-ratchet
```

```bash
oo-ratchet install
```

```bash
oo-ratchet doctor
```

The package declares its target in the `[tool.oo-ratchet.goal]` tables of its
`pyproject.toml`; see the repository README.
