# oo-ratchet plugin for Claude Code

Eight slash commands that run the `oo-ratchet` CLI for you. Typing a command is
the consent to run it. Each command wraps one verb of the CLI and shows what it
printed.

| Command | What it does | Writes files |
|---------|--------------|--------------|
| `/oo-ratchet-dev:setup-dev [SRC]` | A repository's first run: the layer table from `layers --suggest`, the first baselines in `.punt-labs/oo-ratchet/`, and the goal tables | `pyproject.toml`, `.punt-labs/oo-ratchet/` |
| `/oo-ratchet-dev:check-dev [SRC]` | Runs the gates exactly as CI runs them, against the commit where the branch left `main` | no |
| `/oo-ratchet-dev:status-dev [SRC]` | `goal show`: how far the package is from its goal, and the next fixes | no |
| `/oo-ratchet-dev:summary-dev [SRC] [--since SHA]` | `goal summary`: what moved against the goal since a commit | no |
| `/oo-ratchet-dev:update-dev [SRC]` | Refreshes the baselines after a change; it only tightens | `.punt-labs/oo-ratchet/` |
| `/oo-ratchet-dev:goal-dev [CHECK allow N]` | Shows the goal targets, or tightens one in `pyproject.toml`; it never raises an allowance | `pyproject.toml` |
| `/oo-ratchet-dev:advise-dev [SRC]` | `goal propose`: the advisor says what to do next and predicts the impact; it changes nothing | no |
| `/oo-ratchet-dev:improve-dev [--rounds N]` | The loop: each round asks the advisor, makes one fix, checks it and commits it | source, tests, one commit per round |

`improve-dev` runs `oo-ratchet goal guide` and follows what it prints, so the loop
always matches the installed `oo-ratchet`. Each round it asks the advisor
(`goal propose`) and says so; if the advisor has no key or no plan it takes the
first fix of the ranking (`goal show`) and says that instead. No command can
loosen a gate: none runs a relax or a rebaseline.

The plugin ships only the commands. It needs the `oo-ratchet` CLI on the PATH, at a
release newer than 0.7.0 (one that has `oo-ratchet goal guide` and
`oo-ratchet doctor`), and the advisor needs `OPENAI_API_KEY`. `oo-ratchet doctor`
checks both:

```bash
uv tool install punt-oo-ratchet
oo-ratchet doctor
```

The package declares its target in the `[tool.oo-ratchet.goal]` tables of its
`pyproject.toml`; see the repository README.
