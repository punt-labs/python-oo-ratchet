---
type: "Reference"
title: "The layers gate"
description: "The layer-import ratchet: layer tables, what counts as a violation, check and update behaviour, and reviewed policy tightening."
tags: [layers, architecture, gate]
openwiki_generated: true
verified:
  - by: openwiki/0.9.0
    at: 2026-12-28T21:56:10.703Z
sources:
  - id: openwiki-source-b2fb5b7292706f1f79a76a0f
    resource: repo://docs/LAYERS.md
  - id: openwiki-source-9226e286386633d8c96e94cc
    resource: repo://src/oo_ratchet/core/adapters/edgestate.py
  - id: openwiki-source-7e3c7fed6d8378410b7cbb4e
    resource: repo://src/oo_ratchet/core/adapters/statefiles.py
  - id: openwiki-source-66e8caf0278d4ca2fe5d37d3
    resource: repo://src/oo_ratchet/core/domain/layer_table.py
  - id: openwiki-source-958097f5bbfa493f96f5b02c
    resource: repo://src/oo_ratchet/core/domain/layer_violations.py
  - id: openwiki-source-3d666284d7cab09707a134de
    resource: repo://src/oo_ratchet/layers/cli.py
  - id: openwiki-source-452d1b4e8e2632da03f85e6c
    resource: repo://src/oo_ratchet/layers/suggest.py
generated: { by: "claude-code", at: "2026-12-28T21:56:10.703Z" }
---

# The layers gate

`oo-ratchet layers <verb> [SRC ...]` turns the design check's layer rules into a baseline of forbidden import edges that may only shrink. It is the one gate whose baseline holds relationships between modules, not scores of files. This repository runs it on itself with `make check-layers`.

Related pages: [Architecture overview](../architecture/overview.md), [The design check](design.md). The full reference is `docs/LAYERS.md`.

## The layer table

The gate reads `[tool.oo-ratchet.layers]`, from the nearest `pyproject.toml` or the supplied configuration. Two forms exist, chosen by `LayerTable.build` (`core/domain/layer_table.py`):

- **Fixed form:** four lists named `entry`, `adapters`, `application` and `domain`. The package's own table is this form; see [Architecture overview](../architecture/overview.md).
- **Declared form:** when any layer is itself a table, each layer needs a non-empty `prefixes` list and an `imports` list naming the layers it may import. The longest prefix wins, an exact prefix beats a `*` prefix of equal length, and the package root is exempt.

A scalar `mode` key in the table is the gate's advise or enforce setting, not a layer; a table named `mode` is a layer.

## What counts as a violation

`LayerViolations` (`core/domain/layer_violations.py`) resolves each module's imports against the module index and keeps those whose target layer is not in the importing layer's allowed set. In the fixed form an outer ring may import inward but not the reverse, so `domain` imports only `domain`, `application` imports `application` and `domain`, and `adapters` may import anything but `entry`.

The gate over-approximates: it must never pass a forbidden import, and a rare false positive is fixed by restructuring. It counts imports anywhere in a module, including inside functions, and `TYPE_CHECKING` imports. It also counts:

- **Re-exports.** `from pkg import X` is an edge to every module the package's `__init__` imports `X` from. A wildcard import in an `__init__` extends this transitively.
- **Dynamic imports.** A call whose callee's final name is `import_module` or `__import__` with a literal module name is an edge when the name is a module of the scanned package.
- **Domain purity edges** (fixed form only). Each IO module a `domain` module imports (subprocess, socket, json, `os` and so on, from the design check's `domain-io` list) is an edge such as `pkg.domain.model -> subprocess`. A bare `open(...)` call is an edge to `builtins.open`, and a file-system method on a `Path`-evidenced receiver is an edge to `pathlib`. Declared layers have no domain and no purity edges.

A relative import that climbs above the package root fails the check with "unresolvable relative import".

## Verbs

`layers/cli.py` declares the `layers` noun; each verb runs `LayersRun` through `GateCommand` (see [The noun-verb command tree](../architecture/command-tree.md)).

| Verb | Does | Options |
| --- | --- | --- |
| `show` | Prints every forbidden import and each module's ring; `--json` prints the gate's own JSON view. Writes nothing. | |
| `check` | Exits 1 on a forbidden import that is not in the baseline. | `--base-ref REF`, `--require-base`, `--tripwire`, `--allow-config-change` |
| `update` | Adopts the first baseline, then only shrinks it; never adds a forbidden import. | `--allow-ci-write`, `--source REF`, `--allow-config-change` |
| `suggest` | Prints a starter ring table and the reason for each module; writes nothing and is never applied. | |

`LayersRun` scans the package with `LayerScan`. `show`, `check` and `update` need the source inside a git repository; otherwise the run has no verdict (`FAIL: <src> is not inside a git repository`, exit 1). `check` and `update` go to `EdgeGate` (`core/adapters/edgegate.py`). `suggest` reads no git state. An unreadable layer table or module is also no verdict, exit 1; a module nested too deeply for Python to parse counts as one that does not parse.

## Check and update behaviour

- `layers check` fails on a violating edge that is not in `.punt-labs/oo-ratchet/layers-baseline.json` and on a baseline entry that no longer violates (a stale entry). It also fails when a non-root module matches no layer, or a layer matches no module, so a misspelled prefix cannot hide a package.
- Against a base commit, `layers check` fails if the baseline gained an edge, if an edge violates under the base commit's layer configuration and is not in the base baseline, if a layer's `imports` widened, or, in the fixed form, if a module moved to an outer ring or lost its layer.
- `layers update` adopts a first baseline and afterwards only shrinks it. It refuses a package the layers do not fully cover and appends an entry to `.punt-labs/oo-ratchet/layers-audit.jsonl`. Building the gate's state (`EdgeState`, `core/adapters/edgestate.py`) first moves any legacy root file (`.oo-layers-baseline.json`, `.oo-layers-audit.jsonl`) into that directory. It drops rows of packages whose directory no longer exists and records them as retired.
- The baseline is replaced atomically, and the previous baseline is restored if the audit entry cannot be written. The baseline is shared by the repository's packages, and each run reads and rewrites only the scanned package's rows.
- `--tripwire` is the post-merge mode for pushes to `main`: an absent base baseline is the one-time adoption merge and passes.

A module in the source that links to a file outside the repository is refused before either action; see [Source selection](../architecture/source-selection.md).

## Reviewed changes with `--allow-config-change`

**Adopting domain purity edges.** An adopter whose domain modules already import IO adopts those edges once with `oo-ratchet layers update src/pkg/ --allow-config-change --source <ref>`. With the flag, `layers update` may add edges whose layer class is `io`, and `layers check` does not count them as growth. CI runs the flag in that one pull request and in the post-merge push run, and the flag is removed from both afterwards.

**Tightening the policy.** On a repository that already has rows, the flag also lets `layers update` and `layers check` accept a row the base baseline lacked when the import exists in the code at the base commit, the base policy allowed it and the current policy condemns it. The base is scanned in a detached checkout under both policies, only when such a row is present and the policy differs. A new import added in the same change is not in the base code, so it still fails as `baseline grown`, as does every other new row apart from the IO edges above. The audit entry lists accepted rows under `added` and names the base commit under `base`. `layers check` uses the base it is given and `layers update` the merge base of `origin/main` and `HEAD`. When the base cannot be scanned, no row is accepted and the report says why.

## `layers suggest`

`layers suggest` prints a starter fixed-form table, three lists and a summary, and never applies them. A ring comes from intent someone wrote down: a module-level `__ring__ = "domain"` constant, an existing fixed-form table, or a package name such as `domain`, `model`, `application` or `adapters`. Evidence can only refuse intent: a module whose intent is `domain` but which reaches IO, or whose imports break the ring rules, is reported as a conflict instead of placed. The one ring taken from evidence is `entry`, for a module that imports `argparse` or `typer` or is a `[project.scripts]` target. It needs no git repository and writes no file. It exits 0, except that it has no verdict, a one-line failure with exit 1 (`{"error": ...}` under `--json`), when a module does not parse, the source holds no module or is not a package, or `[project.scripts]` or `[tool.oo-ratchet.suggest]` is malformed. Otherwise, with `--json` it prints `{"command": "layers suggest", "exit": 0, "report": [...]}` holding the same text one line per string.

## JSON output

`layers show --json` prints `modules`, `violations` (each with source, target, source layer and target layer) and `unassigned`, plus three keys for drawing a diagram: `module_rings`, `ring_edges` (counts per pair of rings) and `marked_violations` (each tagged `layer` or `io`).

## Relation to the design check

The gate builds on the design check's layer modules rather than duplicating them. The same table drives the design check's `layer-import`, `domain-io` and `unlayered-module` findings, but the design check compares counted findings by `(rule, module, symbol)` while the layers gate baselines exact module-pair edges. For an exact edge-by-edge check of forbidden imports use this gate. See [The design check](design.md).
