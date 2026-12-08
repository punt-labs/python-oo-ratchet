# Files

- [The noun-verb command tree](command-tree.md) - How `oo-ratchet <noun> <verb>` is assembled from Typer groups, how the global --json/-v/-q flags merge, what stdout holds under --json, and which exit code each outcome gets.
- [Architecture overview](overview.md) - How an oo-ratchet noun-verb command reaches a gate, the shared GateCommand run, the core package, the tool commands, and the four rings the package enforces on itself.
- [Source selection and namespaces](source-selection.md) - How gates choose the Python files they scan, join namespace portions, find an unnamed package, refuse paths outside the repository and rebuild the selection at a base commit.
