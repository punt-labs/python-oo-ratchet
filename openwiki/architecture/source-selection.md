---
type: "Reference"
title: "Source selection and namespaces"
description: "How gates choose the Python files they scan, join namespace portions, find an unnamed package, refuse paths outside the repository and rebuild the selection at a base commit."
tags: [source-selection, namespaces, containment]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T21:56:10.703Z
sources:
  - id: openwiki-source-a07ffcd730be257a809b03b3
    resource: repo://docs/REFERENCE.md
  - id: openwiki-source-dd75b770c7ea143216b64d94
    resource: repo://src/oo_ratchet/cli_options.py
  - id: openwiki-source-271308f6d7956b7a14f45b3e
    resource: repo://src/oo_ratchet/cli_run.py
  - id: openwiki-source-fa036f0db296c978c472e073
    resource: repo://src/oo_ratchet/cli_verbs.py
  - id: openwiki-source-b73b85790c46c444f53b0922
    resource: repo://src/oo_ratchet/core/adapters/basescores.py
  - id: openwiki-source-013f0294eda7d79c0eec0334
    resource: repo://src/oo_ratchet/core/adapters/containment.py
  - id: openwiki-source-e85febab8ea6251e82bd2f96
    resource: repo://src/oo_ratchet/core/adapters/edgebaseroot.py
  - id: openwiki-source-835590899b4526e8314b5764
    resource: repo://src/oo_ratchet/core/adapters/edgegate.py
  - id: openwiki-source-16cd18f6b78a2077ad8de53b
    resource: repo://src/oo_ratchet/core/adapters/metricstate.py
  - id: openwiki-source-b8f69a6ddebefb86afb9a257
    resource: repo://src/oo_ratchet/core/adapters/oostate.py
  - id: openwiki-source-6b0e9b7bc992899301739d96
    resource: repo://src/oo_ratchet/core/adapters/tallyrepo.py
  - id: openwiki-source-b397a73987c1fed367b03c0a
    resource: repo://src/oo_ratchet/core/adapters/tallystate.py
  - id: openwiki-source-1cf438022416fff29380a432
    resource: repo://src/oo_ratchet/core/domain/parsing.py
  - id: openwiki-source-708ad9324848a34c46dcde20
    resource: repo://src/oo_ratchet/design/enforcement/output.py
  - id: openwiki-source-d38b1baae12d5afd28492e79
    resource: repo://src/oo_ratchet/gate_options.py
  - id: openwiki-source-3d666284d7cab09707a134de
    resource: repo://src/oo_ratchet/layers/cli.py
  - id: openwiki-source-8ec7f6fc6130fcc6855ae8f4
    resource: repo://src/oo_ratchet/source_history.py
  - id: openwiki-source-e3d303b05f0a44a9513c7d80
    resource: repo://src/oo_ratchet/source_set.py
  - id: openwiki-source-ed90944db33cd89b7d6b4681
    resource: repo://src/oo_ratchet/sources.py
  - id: openwiki-source-9ae586497c57cd5af60bc069
    resource: repo://tests/test_check_base_selection.py
  - id: openwiki-source-0065faec101c2a54179bedf3
    resource: repo://tests/test_unbuildable_tree.py
generated: { by: "claude-code", at: "2026-12-28T21:56:10.703Z" }
---

# Source selection and namespaces

Every gate scans the same kind of input: a set of Python files. This page explains how the files are chosen, how several physical directories can be joined into one import namespace, and how the same selection is rebuilt at a base commit so a gate can compare the working tree with history.

Related pages: [Architecture overview](overview.md), [The noun-verb command tree](command-tree.md), [The oo gate](../gates/oo.md), [The coupling gate](../gates/coupling.md).

## Two ways to name the source

Every verb that takes a source accepts the same operands: `SRC ...` (zero or more paths) and `--namespace NS`, declared once as `Opt.SOURCE_OPTIONS` in `cli_options.py` (see [The noun-verb command tree](command-tree.md)). When the verb runs, `Call.options` hands both to `GateOptions.select` (`gate_options.py`), which calls `Sources.select`. It returns one of two things:

- **A legacy `Path`.** When exactly one root is given and `--namespace` is absent, the root is used as a plain package directory, as it always was. `SourceSelection.require_package` then requires an `__init__.py` in it and refuses a directory that is not a package, with a message telling the user to pass `src/<package>`.
- **A `Sources` object.** When several roots are given, or a namespace is named, the roots are joined into one PEP 420 namespace. The command line wraps this in a `SourceSelection`.

A selection failure (`ValueError` or `OSError`) becomes a `typer.BadParameter`, which `Invocation` reports as an input error: one `oo-ratchet <noun> <verb>: error: ...` line on stderr (and `{"error": ...}` under `--json`) and exit 2, never a traceback.

## Configured roots and the namespace

`Sources.select` reads `[tool.oo-ratchet]` from the nearest `pyproject.toml`, searching from the current directory upward and stopping at the root of a checkout with its own policy. `CheckoutRoot` decides that: a `.git` directory, a linked worktree and a `--separate-git-dir` repository end the search, while a submodule belongs to the project above it. Two keys apply:

- `namespace` supplies the namespace when `--namespace` is absent.
- `roots` is a list of non-empty path or glob strings, relative to the directory that holds the `pyproject.toml`. They are used when no `src` argument is given.

Failure cases raise `ValueError` with a specific message: no roots where a namespace or configuration needs them (`the following arguments are required: src`), configured roots without a namespace, `roots` that is not a list of non-empty strings, and a root pattern that matches nothing. Matched roots are resolved, de-duplicated and sorted. A directory that a root pattern needs to list and cannot raises `IncompleteScanError`.

## When nothing names the source

With no `src`, no `--namespace` and no `roots` or `namespace` key, `Sources.select` looks for the project's own package under `src/`: the entry spelled like the `[project]` name, which must be a package, or else the only code there when that code is a package. It logs a warning naming what it scans. Several candidates, none, a link leading out of the project or a directory that is its own checkout are errors.

## Paths outside the repository

The verbs that judge or write (`check`, `update`, `reconcile`, `rebaseline` with or without `--file`, `relax`, and `oo audit`) refuse, with exit 2 and nothing written, a source or a `--file` that leads outside the repository once symbolic links are followed, and anything in a repository nested inside it (another repository, a submodule, a linked worktree). `layers` takes the repository that holds its source; the other gates take the working directory's repository, or the working directory itself when it is in none. A path the file system will not answer for stops the run as an incomplete scan. The views (`show`, `log`, `layers suggest`) write no baseline or audit entry and are not held to the repository. Every `oo`, `coupling` and `suppressions` verb, views included, and `layers check` and `layers update` open the gate's state (`OoState`, `MetricState`, `TallyState`, `EdgeState`), which runs `StateMigration` and moves a legacy root state file into `.punt-labs/oo-ratchet/`; `layers show` and `layers suggest` never build `EdgeGate`, so they leave such a file in place. `layers show` needs its source inside a git repository.

A source inside the repository must also be spelled as it is on disk. A file system that ignores letter case opens `src/PKG` for `src/pkg`, but the baseline keys it would produce match nothing git reports, so the same actions refuse it with exit 2; when the repository directory itself is respelled, the refusal says so.

A baseline row keyed outside the repository (an absolute or `../` key written by an earlier version) fails `oo check` and `coupling check` with exit 1, naming the rows. `update --base-ref REF` or `rebaseline --reason TEXT` on a source inside the repository drops such rows.

The rules are in `docs/REFERENCE.md`, "Paths Outside the Repository"; the code is `core/adapters/containment.py`.

## What `Sources` guarantees

`Sources` (in `sources.py`) is a frozen dataclass holding the roots, the namespace, an optional project directory and the original patterns. Construction validates it:

- The namespace must be a valid Python identifier and not a keyword.
- There must be at least one root, and every root must be a directory named exactly like the namespace.
- Every Python file gets a key relative to its own root; two files with the same key are rejected as a duplicate module, and a selection with no Python modules is rejected.

The roots stay the real physical directories. No merged or synthetic source tree is built. `Sources.files` lists each `*.py` file once, skips names that start with a dot, and sorts the result. `anchor` is the common ancestor of all roots and is where project configuration lookup starts.

The module key for a file is the dotted path relative to its owning root, with a trailing `__init__` dropped.

## `SourceSelection`: one interface for both forms

`SourceSelection` (in `source_set.py`) wraps either a lone `Path` or a `Sources` and gives gates one interface:

- `select(legacy, namespace)` applies one function to a lone path or another to namespace portions.
- `files()`, `roots`, `anchor`, `namespace`, `project`, `key_for(path)` and `relative_path(path)` answer the same questions for both forms.
- `layer_settings` finds the layers table in the nearest pyproject above the configuration anchor.
- `inside(root)` requires every portion, not only the common anchor, to lie inside the repository.
- `package_dirs()` returns the non-root regular packages, and `contains(component)` tells whether any portion owns a directory.
- `name` and `package_name` give the package spelling used for coupling import resolution and for design, preserving legacy symlink spelling.

The module keeps the name `source_set` because the layers baseline stores its import edges by module name.

## Reading and parsing a module

Every gate reads and parses a module the same way, so they agree on which files they could not scan.

- `Sources.text` (reached as `SourceSelection.read_source`) returns a file's UTF-8 text. A file that cannot be read or decoded raises `IncompleteScanError`: it was not measured, so the run stops with exit 2. That is a different failure from a file that reads but does not parse.
- `parse_module` (`core/domain/parsing.py`) is the one place that parses. `parse_source(path)` in `source_set.py` reads and parses a file with it.
- A module Python cannot build a syntax tree for, because one expression is nested too deeply, is a syntax error. `depth_as_syntax_error` turns the `RecursionError`, or the `MemoryError` Python raises with a message, into a `SyntaxError`. Each gate then treats the file as it treats any file with a syntax error: `design list` skips it as unparseable and the `oo` and `coupling` gates report an incomplete scan. A `MemoryError` with no message is the machine out of memory and propagates.
- `main` raises the recursion limit to 20,000 for the run (see [The noun-verb command tree](command-tree.md)). A module that parses but is too deep for a later walk of its tree still stops the run with an error in every gate (`docs/REFERENCE.md`).

## Reproducing the selection at a base commit

Gates that compare against a base ref must scan the base with the same selection. `SourceHistory` (`source_history.py`) translates one selection across a checkout, in two ways.

**What the commit itself would have selected** (`as_committed`). The `oo` and `coupling` gates use it through `BaseScores` (`core/adapters/basescores.py`), which opens a scratch checkout of the commit (`GitScratchTree`) and scores it with the gate's own scorer, so both sides of a comparison are measured by the same code. A commit is scanned once per run.

- A selection that came from the settings takes the settings of the checked-out tree (`Sources.declared`), so a configured root that moved is found where it was. Any other selection takes the same paths there. Renames widen neither.
- `Sources.declared` returns `None` only when the tree's `pyproject.toml` declares neither `roots` nor `namespace`; a tree that declares one without the other is invalid.
- Every root must resolve inside the scratch checkout; one that leads out of it is refused.
- A base tree that makes no valid selection (bad settings, roots that match nothing, a duplicate module, a root outside the checkout, an incomplete scan) gives no scores. The run logs one warning, `no scores from the base commit <ref>: <reason>; files without a base row are judged as new`, and goes on. Only a failing git command stops the run.
- Files of the current selection that the commit held outside its own selection are scored with their outermost package there and marked `outside`: such a file is new to a file with no baseline row.
- A file renamed since the commit is reported under its current path (`git` rename pairs from `GitRepo.changes_since`). A file at the base that cannot be read is replaced by an unparseable stand-in in the scratch tree, so another file's problem does not stop the scan.

How the gates use these scores is on [The oo gate](../gates/oo.md) and [The coupling gate](../gates/coupling.md).

**The same portions, with renames** (`at_base`, `at`, `patterns`). The suppressions scan (`core/adapters/tallyrepo.py`), the design comparison (`design/enforcement/output.py`) and the layers base scan (`core/adapters/edgebaseroot.py`) use it.

- For a legacy `Path` it re-roots the path under the checkout (`tree / path.relative_to(repo)`).
- For a `Sources` it builds glob patterns from the current roots (with the directory name replaced by the namespace) and from any rename whose old path contains the namespace and whose new path lies under a current root. It globs those patterns in the tree, keeps the directories and builds a `Sources` with the same namespace. A matched path that resolves outside the checkout raises `ValueError`. If no historical root is found it falls back to the first current root's relative location.
- `metrics` re-keys a base metrics dictionary so renamed files pair with their base entry.

## Tests

`tests/test_namespace_sources.py` and `tests/test_namespace_gates.py` cover the selection and the gates that use it; `tests/test_outside_repository.py` covers the refusal. `tests/test_check_base_selection.py` and `tests/test_check_no_base_row.py` cover the selection a base commit makes; `tests/test_unbuildable_tree.py` covers a module too deep to parse, with the depth computed from the running interpreter.
