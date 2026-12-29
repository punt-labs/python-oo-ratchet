"""The target a repository declares in ``[tool.oo-ratchet.goal]``."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import ClassVar, Self

from .findings import Rules
from .mode import Mode, ModeError
from .parsed import as_strings, is_table
from .reviewed import ReviewedError, Reviews


class GoalConfigError(Exception):
    """``[tool.oo-ratchet.goal]`` is missing or malformed."""


def parse_mode(raw: object, where: str) -> Mode:
    """Return the mode ``raw`` names, or raise ``GoalConfigError`` naming ``where``."""
    try:
        return Mode.parse(raw, where)
    except ModeError as exc:
        raise GoalConfigError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class Target:
    """What "done" means for one check: how many gaps it may have, and its mode.

    A ``borrowed`` target is another commit's, lent to say what to count in a
    commit that declared none: it may name ignores that commit does not have.
    """

    mode: Mode
    allow: int
    rules: frozenset[str] = frozenset()
    accept: frozenset[tuple[str, str]] = frozenset()
    reviewed: Reviews = field(default_factory=Reviews)
    borrowed: bool = False

    @property
    def counting(self) -> tuple[frozenset[object], ...]:
        """Return what decides which gaps are counted; allow and mode do not."""
        return (
            frozenset(self.rules),
            frozenset(self.accept),
            self.reviewed.design_names(),
        )

    @classmethod
    def from_table(cls, name: str, table: object, default: Mode) -> Self:
        """Validate the ``[tool.oo-ratchet.goal.<name>]`` table.

        ``accept`` is read for ``suppressions`` only: the ``(pattern, rule)``
        pairs of ruff's per-file-ignores that the repository keeps on purpose.
        """
        where = f"[tool.oo-ratchet.goal.{name}]"
        keys: set[str] = {"mode", "allow"}
        if name == "suppressions":
            keys.add("accept")
        body = _body(where, table, keys)
        raw = body.get("mode")
        accept: frozenset[tuple[str, str]] = frozenset()
        if "accept" in body:
            accept = _accept(where, body["accept"])
        return cls(
            default if raw is None else parse_mode(raw, where),
            _allow(where, body.get("allow", 0)),
            accept=accept,
        )


def _body(where: str, table: object, keys: set[str]) -> dict[str, object]:
    """Return ``table`` when it is a table holding only ``keys``."""
    if not is_table(table):
        msg = f"{where} must be a table"
        raise GoalConfigError(msg)
    unknown = set(table) - keys
    if unknown:
        msg = f"unknown {where} keys: {sorted(unknown)}"
        raise GoalConfigError(msg)
    return table


def _allow(where: str, allow: object) -> int:
    if isinstance(allow, bool) or not isinstance(allow, int) or allow < 0:
        msg = f"{where}: allow must be an integer of 0 or more, not {allow!r}"
        raise GoalConfigError(msg)
    return allow


def _accept(where: str, raw: object) -> frozenset[tuple[str, str]]:
    """Return the ``(pattern, rule)`` pairs ``raw`` accepts."""
    if not is_table(raw):
        msg = f"{where}: accept must be a table of pattern = [rules], not {raw!r}"
        raise GoalConfigError(msg)
    pairs: set[tuple[str, str]] = set()
    for pattern, codes in raw.items():
        names = as_strings(codes)
        if not names:
            msg = f"{where}: accept[{pattern!r}] must be a non-empty list of rules"
            raise GoalConfigError(msg)
        pairs.update((pattern, name) for name in names)
    return frozenset(pairs)


def _reviews(where: str, raw: object, counted: frozenset[str]) -> Reviews:
    """Return the ``reviewed`` records of ``raw`` for a target counting ``counted``."""
    try:
        return Reviews.parse(raw, counted)
    except ReviewedError as exc:
        msg = f"{where}: {exc}"
        raise GoalConfigError(msg) from exc


class DesignTargets:
    """The ``design`` and ``design-advisory`` tables: which rules each counts.

    ``design`` holds the gate-capable rules and may be enforced.
    ``design-advisory`` holds the rest, resolves to advise whatever the ``goal``
    mode says, and refuses ``mode = "enforce"``. It alone takes ``reviewed``:
    the findings the repository looked at and left, which it does not count.
    When a ``layers`` target is declared it counts the layer rules, so
    ``design`` leaves them out.
    """

    NAMES = ("design", "design-advisory")
    LEAVES = "design-advisory"
    OWN_KEYS: ClassVar[dict[str, frozenset[str]]] = {
        "design": frozenset({"rules"}),
        "design-advisory": frozenset({"rules", "reviewed"}),
    }
    LAYER_RULES = frozenset({"layer-import", "domain-io", "unlayered-module"})
    GATE = Rules.GATE_CAPABLE
    ADVISORY = frozenset(Rules) - Rules.GATE_CAPABLE

    _tables: dict[str, object]
    _mode: Mode
    _taken: frozenset[str]

    def __new__(cls, checks: dict[str, object], mode: Mode, *, layers: bool) -> Self:
        """Hold the ``design`` tables in ``checks`` and the goal's ``mode``.

        ``layers`` says a ``layers`` target is declared, so the design target
        leaves the layer rules to it.
        """
        self = super().__new__(cls)
        self._tables = checks
        self._mode = mode
        self._taken = cls.LAYER_RULES if layers else frozenset()
        return self

    def resolve(self) -> tuple[Target | None, Target | None]:
        """Return the validated ``design`` and ``design-advisory`` targets."""
        design = self._target("design", self._mode, self.GATE)
        listed: frozenset[str] = design.rules if design is not None else frozenset()
        advisory = self._with_reviews(
            self._target("design-advisory", Mode.ADVISE, self.ADVISORY - listed)
        )
        if advisory is not None and advisory.mode is Mode.ENFORCE:
            msg = (
                "[tool.oo-ratchet.goal.design-advisory]: mode 'enforce' is refused: "
                "these rules are wrong too often to fail a build on"
            )
            raise GoalConfigError(msg)
        if design is not None:
            self._require_enforceable(design)
        if design is not None and advisory is not None:
            self._require_disjoint(design, advisory)
        return design, advisory

    def _target(
        self, name: str, default: Mode, builtin: frozenset[str]
    ) -> Target | None:
        if name not in self._tables:
            return None
        table = self._tables[name]
        where = f"[tool.oo-ratchet.goal.{name}]"
        if not is_table(table):
            msg = f"{where} must be a table"
            raise GoalConfigError(msg)
        rest = {k: v for k, v in table.items() if k not in self.OWN_KEYS[name]}
        target = Target.from_table(name, rest, default)
        rules = self._rules(where, table["rules"]) if "rules" in table else None
        return replace(target, rules=builtin - self._taken if rules is None else rules)

    def _with_reviews(self, advisory: Target | None) -> Target | None:
        """Return ``advisory`` holding the findings its table records as reviewed."""
        if advisory is None:
            return None
        table = self._tables[self.LEAVES]
        none: list[object] = []
        raw = table.get("reviewed", none) if is_table(table) else none
        where = f"[tool.oo-ratchet.goal.{self.LEAVES}]"
        return replace(advisory, reviewed=_reviews(where, raw, advisory.rules))

    def _rules(self, where: str, raw: object) -> frozenset[str]:
        self._require_nonempty(where, raw)
        names = as_strings(raw)
        if names is None:
            msg = f"{where}: rules must be a list of rule names, not {raw!r}"
            raise GoalConfigError(msg)
        known = {str(r) for r in Rules}
        unknown = sorted(set(names) - known)
        if unknown:
            msg = f"{where}: unknown rules {unknown}; known rules are {sorted(known)}"
            raise GoalConfigError(msg)
        covered = sorted(set(names) & self._taken)
        if covered:
            msg = f"{where}: rules {covered} are counted by the layers target"
            raise GoalConfigError(msg)
        return frozenset(names)

    @staticmethod
    def _require_nonempty(where: str, raw: object) -> None:
        if isinstance(raw, list) and not raw:
            msg = (
                f"{where}: rules must name at least one rule; "
                "omit the key for the default set"
            )
            raise GoalConfigError(msg)

    def _require_enforceable(self, design: Target) -> None:
        loose = sorted(design.rules - self.GATE)
        if design.mode is Mode.ENFORCE and loose:
            msg = (
                f"[tool.oo-ratchet.goal.design]: mode 'enforce' needs gate-capable "
                f"rules only; advisory rules {loose} belong in design-advisory"
            )
            raise GoalConfigError(msg)

    @staticmethod
    def _require_disjoint(design: Target, advisory: Target) -> None:
        both = sorted(design.rules & advisory.rules)
        if both:
            msg = f"rules {both} are in both design and design-advisory"
            raise GoalConfigError(msg)


@dataclass(frozen=True, slots=True)
class GoalSpec:
    """The declared target: one ``Target`` for each check the repository names."""

    layers: Target | None = None
    design: Target | None = None
    design_advisory: Target | None = None
    oo: Target | None = None
    coupling: Target | None = None
    suppressions: Target | None = None
    DEFAULT_TRADE_CAP: ClassVar[int] = 5
    trade_cap: int = DEFAULT_TRADE_CAP

    SETTINGS = frozenset({"mode", "trade-cap", "llm"})
    SUPPORTED = frozenset(
        {"layers", "design", "design-advisory", "oo", "coupling", "suppressions"}
    )

    @classmethod
    def from_table(cls, table: dict[str, object]) -> Self:
        """Validate a parsed ``[tool.oo-ratchet.goal]`` table."""
        mode = parse_mode(table.get("mode", "advise"), "[tool.oo-ratchet.goal]")
        checks = {n: raw for n, raw in table.items() if n not in cls.SETTINGS}
        for name in checks:
            cls._require_supported(name)
        if not checks:
            msg = "no [tool.oo-ratchet.goal.<check>] table: declare at least one target"
            raise GoalConfigError(msg)
        layers = None
        if "layers" in checks:
            layers = Target.from_table("layers", checks["layers"], mode)
        design, advisory = DesignTargets(
            checks, mode, layers=layers is not None
        ).resolve()
        return cls(
            layers,
            design,
            advisory,
            cls._target(checks, "oo", mode),
            cls._target(checks, "coupling", mode),
            cls._target(checks, "suppressions", mode),
            trade_cap=cls._trade_cap(table.get("trade-cap", cls.DEFAULT_TRADE_CAP)),
        )

    @staticmethod
    def _trade_cap(raw: object) -> int:
        if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
            msg = f"[tool.oo-ratchet.goal]: trade-cap must be 0 or more, not {raw!r}"
            raise GoalConfigError(msg)
        return raw

    @staticmethod
    def _target(checks: dict[str, object], name: str, mode: Mode) -> Target | None:
        if name not in checks:
            return None
        return Target.from_table(name, checks[name], mode)

    def targets(self) -> tuple[tuple[str, Target], ...]:
        """Return each declared check's name and target, in report order."""
        every = (
            ("layers", self.layers),
            ("design", self.design),
            ("design-advisory", self.design_advisory),
            ("oo", self.oo),
            ("coupling", self.coupling),
            ("suppressions", self.suppressions),
        )
        return tuple((name, t) for name, t in every if t is not None)

    def design_targets(self) -> tuple[tuple[str, Target], ...]:
        """Return the declared design and design-advisory targets."""
        return tuple((n, t) for n, t in self.targets() if n in DesignTargets.NAMES)

    @classmethod
    def _require_supported(cls, name: str) -> None:
        if name in cls.SUPPORTED:
            return
        msg = f"[tool.oo-ratchet.goal] key {name!r} is unknown"
        raise GoalConfigError(msg)
