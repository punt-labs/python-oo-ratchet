# Contributing

Python 3.13 or newer, managed by `uv`. Use the `make` targets, not the raw
tools. [CLAUDE.md](CLAUDE.md) explains how the repository checks itself, and
[docs/WORKFLOW.md](docs/WORKFLOW.md) is how work moves from an issue to a
merged pull request.

```bash
uv sync
```

```bash
make lint
```

```bash
make type
```

```bash
make test
```

```bash
make check
```

`make check` runs lint, type, test, every gate and the goal check on this
package. On a clean `main` the gates see no touched files and pass. To check a
branch the way CI does, against its merge base:

```bash
make check-branch
```

After a change under `src/oo_ratchet/`, rewrite the OO and coupling baselines
against the merge base and commit them with the source:

```bash
make update-branch
```

Run one test class or tier:

```bash
uv run pytest tests/oo/test_oo_cli.py::TestVerbOptions -m ""
```

```bash
uv run pytest -m slow
```

```bash
uv run pytest tests/design/test_design_evals.py
```

The docs are checked by `tests/test_docs_structure.py` and
`tests/test_readme_guide.py`, which run in `make test`. Every command in
`docs/CONFIGURING.md` must name a real gate, one of its verbs, and only options that verb accepts.
