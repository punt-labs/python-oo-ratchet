"""One advisory design finding and the catalogue of rules that produce them."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum, nonmember
from typing import TYPE_CHECKING

from .smells import SMELLS

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True, slots=True)
class Finding:
    """A class or import the design check thinks is worth a human look."""

    rule: str
    path: str
    line: int
    symbol: str
    detail: str
    size: float = 1.0
    """How far over its limit it is, as a share of it; 1 when unsized."""
    target: str = ""
    """The scanned module an import finding points at; its symbol may name it."""

    @dataclass(frozen=True, slots=True)
    class Site:
        """Where in a file a finding points: a line and the symbol found there."""

        line: int
        symbol: str

    @classmethod
    def at(cls, rule: Rules, path: Path, site: Finding.Site, detail: str) -> Finding:
        """Return the ``rule`` finding at ``site`` of the file at ``path``."""
        return cls(rule, str(path), site.line, site.symbol, detail)

    def sized(self, size: float) -> Finding:
        """Return this finding with the size its measured limit gives it."""
        return replace(self, size=size)

    def as_dict(self) -> dict[str, str | int]:
        """Return the finding as a JSON-serializable row."""
        return {
            "rule": self.rule,
            "path": self.path,
            "line": self.line,
            "symbol": self.symbol,
            "detail": self.detail,
        }


class Rules(StrEnum):
    """The design rules, in report order, each with what it looks for."""

    STATELESS_SINGLE = "stateless-single-method"
    STATELESS_BAG = "stateless-function-bag"
    GETTER_HEAVY = "getter-heavy"
    CONCRETE_IMPORT = "concrete-cross-package-import"
    LAYER_IMPORT = "layer-import"
    DOMAIN_IO = "domain-io"
    UNLAYERED_MODULE = "unlayered-module"
    THICK_ENTRY = "thick-entry"
    ENVIED_DATA = "envied-data"
    FEATURE_ENVY = "feature-envy"
    MESSAGE_CHAIN = "message-chain"
    DATA_CLUMP = "data-clump"
    MISPLACED_FUNCTION = "misplaced-function"
    PRIMITIVE_PARAMS = "primitive-params"
    TAG_SWITCH = "tag-switch"
    MIDDLE_MAN = "middle-man"
    SPLIT_COHESION = "split-cohesion"
    TEMPORARY_FIELD = "temporary-field"
    GLOBAL_STATE = "global-state"
    MUTABLE_DATA = "mutable-data"
    SHOTGUN_SURGERY = "shotgun-surgery"
    HOLLOW_CLASS = "hollow-class"
    SPLIT_CLASS = "split-class"
    PRIVATE_BUNDLE = "private-bundle"
    NEAR_COPY = "near-copy"
    EMPTY_SUBCLASS = "empty-subclass"
    THIN_WRAPPER = "thin-wrapper"
    LONE_IMPLEMENTATION = "lone-implementation"
    REFUSED_BEQUEST = "refused-bequest"
    MISPLACED_CLASS = "misplaced-class"
    TOO_VISIBLE = "too-visible"
    LOOP_PIPELINE = "loop-pipeline"
    INSIDER_TRADING = "insider-trading"
    SIZE_CAP = "size-cap"

    # Rules measured right at least 90% of the time on vox, quarry, lux and
    # z-spec (docs/architecture/b4-design-precision.md). ``design check`` blocks on
    # an added key of these rules and no others. ``hollow-class``,
    # ``split-class``, ``private-bundle``, ``near-copy``, ``empty-subclass``,
    # ``thin-wrapper`` and ``misplaced-class`` are not in that record: each
    # states a fact about the code.
    GATE_CAPABLE = nonmember(
        frozenset(
            {
                "layer-import",
                "size-cap",
                "thick-entry",
                "unlayered-module",
                "stateless-single-method",
                "hollow-class",
                "split-class",
                "private-bundle",
                "near-copy",
                "empty-subclass",
                "thin-wrapper",
                "misplaced-class",
            }
        )
    )

    # The rules whose findings are Tier 0, the top priority class.
    TIER0 = nonmember(frozenset({"size-cap", "layer-import", "domain-io"}))

    @property
    def description(self) -> str:
        """Return what the rule looks for."""
        return _DESCRIPTIONS[self]

    @property
    def guidance(self) -> tuple[str, ...]:
        """Return its report lines: the smell it reports and when to leave it.

        A gate-capable rule adds that ``design check`` fails a new finding:
        leaving one is for a finding the code already has.
        """
        name, leave = SMELLS[self]
        lines = (f"smell: {name}.", f"leave it when: {leave}")
        if self in Rules.GATE_CAPABLE:
            return (*lines, "design check fails a change that adds one.")
        return lines

    @classmethod
    def ordered(cls) -> tuple[Rules, ...]:
        """Return the rules in report order."""
        return tuple(cls)


_DESCRIPTIONS: dict[str, str] = {
    "stateless-single-method": (
        "stateless class with one public method: a function-object"
    ),
    "stateless-function-bag": (
        "stateless class with several public methods: a namespace"
    ),
    "getter-heavy": "most public members only return a stored field",
    "concrete-cross-package-import": (
        "stateful concrete class imported across packages, not a Protocol/ABC"
    ),
    "layer-import": "module imports a layer further out",
    "domain-io": "domain module imports IO or calls builtin open",
    "unlayered-module": "module matches no declared layer",
    "thick-entry": "entry function has cyclomatic complexity greater than four",
    "envied-data": "data class fields are read together in another module",
    "feature-envy": "a typed parameter's attributes dominate a function",
    "message-chain": "a function reaches through one object into those behind it",
    "data-clump": "four or more names shared by at least three owners",
    "misplaced-function": "public function belongs on a project class",
    "primitive-params": "public signature needs at least three primitive values",
    "tag-switch": "three or more arms dispatch on the same tag",
    "middle-man": "public methods only forward to one collaborator",
    "split-cohesion": "instance methods form disconnected LCOM4 components",
    "temporary-field": "field one method sets and few methods of its class read",
    "global-state": "module-level name that functions or methods change",
    "mutable-data": "function that changes a value its caller still holds",
    "shotgun-surgery": "three or more files that most commits change together",
    "hollow-class": "a function written as a class, or one that only hands on work",
    "split-class": "one class cut into several subclasses, each built for one call",
    "private-bundle": "small private field bundle held by one class of its module",
    "near-copy": "one of several classes in a package that differ only in their data",
    "empty-subclass": "subclass that adds nothing to its base",
    "thin-wrapper": "class that wraps one value and adds nothing, held by one class",
    "lone-implementation": "interface with one implementation, in its own package",
    "refused-bequest": "subclass that rejects what it inherits from its base",
    "misplaced-class": "class alone in its module that one other module uses",
    "too-visible": "public class that only its own module uses",
    "loop-pipeline": "for loop whose whole body builds one value",
    "insider-trading": "two classes or modules use each other's private names",
    "size-cap": "symbol exceeds a Tier 0 size or complexity ceiling",
}
