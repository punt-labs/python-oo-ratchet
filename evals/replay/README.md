# Replay cases

`cases.toml` lists real classes from this repository's history. A person judged
each one `sub-scale` (a class that does not carry its weight), `sound`, or
`disputed`. Each case names the commit whose tree holds the class and quotes the
evidence for the label.

`tests/design/test_replay_cases.py` reads each named commit's `src/oo_ratchet`
and `pyproject.toml` from git, scans the tree with the design scanner, and
checks the label:

- `sub-scale`: the scan reports at least one finding on the class.
- `sound`: the scan reports none.
- `disputed`: only that the class exists at that commit.

A `sub-scale` case the scanner does not report yet is listed in `UNREPORTED` in
the test and runs as a strict expected failure; the list is empty. A change that makes the scanner
report it removes it from that list. A change that makes the scanner report a
`sound` class fails the test.

The cases need the repository's history. CI checks out with `fetch-depth: 0`.
A commit that git cannot read fails the test.

To add a case, add a table to `cases.toml` and run
`uv run pytest tests/design/test_replay_cases.py -m ""`.
