# Files

- [Architecture overview](overview.md) - How an oo-ratchet command line reaches a gate, the shared gate command flow, the core package and the four rings the package enforces on itself.
- [Source selection and namespaces](source-selection.md) - How gates choose the Python files they scan, join namespace portions, find an unnamed package, refuse paths outside the repository and rebuild the selection at a base commit.
