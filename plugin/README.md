# oo-ratchet plugin for Claude Code

Adds one slash command, `/oo-ratchet:improve --rounds N`. It runs
`oo-ratchet goal guide` and follows the instructions that command prints, so
the instructions always match the installed `oo-ratchet`.

The plugin ships only the command. It needs the `oo-ratchet` CLI on the PATH,
at a release newer than 0.7.0 that contains `oo-ratchet goal guide`:

```bash
uv tool install punt-oo-ratchet
```

The package declares its target in the `[tool.oo-ratchet.goal]` tables of its
`pyproject.toml`; see the repository README.
