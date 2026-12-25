# Design evals

Each directory contains two isolated, importable `loans` packages and one shared
`behavior.py`. The public `loans.api.quote(days)` contract covers zero, normal,
multi-week and invalid loan durations. The god-class pair deliberately keeps a
600-plus-line tariff catalogue on the bad side; the good side represents the
same thirty tariffs as values. The over-split pair recomposes six function
objects in separate files into one stateful loan with related operations.

`expected.toml` keys use paths relative to `loans/` and qualified symbols, not
line numbers. The layer-leak pair additionally declares the proposed
`[tool.oo-ratchet.layers]` contract in `layers.toml`, consumed by the scanner.
The evals do not change production ratchet gates.

Run `uv run pytest tests/design/test_design_evals.py`. All seeded rules are implemented;
recall, precision and ordering include D1-D10, layer rules and Tier 0 size caps.
Precision checks cover every seeded rule. The `decoys` pair declares its rings in
`layers.toml`; with them, the `entry.py` wiring of `FeeStore` in layer-leak does not
fire, because `concrete-cross-package-import` is scoped by ring. `adapters/gateway.py` in both
variants is a three-method class with no fields: `split-cohesion` does not fire on a
class whose methods touch no field and call no other method (B4 measured 14 of 30
sampled findings of that shape). The rings exempt a stateless class in `adapters`
only when the tree uses it as a value. `Codec` in `adapters/wire.py` is called only
as `Codec.from_wire(...)` and nothing names `Gateway`, so `stateless-single-method`
reports `Codec` and `stateless-function-bag` reports `Gateway` in both variants. The
pair holds both as sound, so each is a strict expected failure (`KNOWN_FALSE` in the
test). One known misfire is open and not seeded: the
stateless rules read a class whose only data is a mutated `ClassVar` as stateless.

The domain-ring pair declares rings in `layers.toml`: a domain module importing a
concrete class from another domain package is not reported in either variant, while
an adapters module importing a concrete adapters class is reported in bad only
(good depends on a `Protocol`).

The layer-leak pair passes its `layers.toml` to the scanner; its four layer
expectations are implemented checks, not future-rule xfails. The ring-precision
pair carries a `layers.toml` too.

## Approved PR3b expectation updates

- Bad tag-switch `policy.py:fee` additionally expects `primitive-params`:
  `kind: str` and `days: int` are two primitive parameters. The good variant
  still expects no findings.
- Bad god-class `library.py` additionally expects `size-cap` on `<module>`:
  its 608 code lines exceed 400, independently of the existing `Library`
  method-count overflow. These are separate stable keys.

No behavior fixtures changed. LCOM4 excludes `__init__`, `__new__` and
`__post_init__` from both the method count and graph: initialization does not
connect otherwise independent groups of behavior.
Properties, cached properties, setters and deleters are accessors, not methods,
so they also stay out of the LCOM4 count and graph. The tag-switch fixture's
contiguous early-return `if` statements are a structural dispatch chain.

`make type` runs strict mypy separately for every variant plus its shared
behavior file, since every variant intentionally uses the same package name.
Pyright and Ruff cover all evals. The self-ratchets retain their `src/` scope.
