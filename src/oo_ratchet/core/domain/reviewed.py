"""Design findings a repository reviewed and left as they are, each with a reason."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Self

from .findings import Rules
from .parsed import is_list, is_table
from .smell_candidate import LINE_CHARS, Smell

NEEDED = ("rule", "path", "symbol", "reason")
OPTIONAL = "detail"
FindingKey = tuple[str, str, str]
# A smell the advisor judges is left out by its name. No design rule finds it.
_SMELLS = frozenset(str(smell) for smell in Smell)
# The one smell whose symbol can hold several places, so a detail picks one.
_BY_LINE = str(Smell.COMMENTS)


class ReviewedError(ValueError):
    """A ``reviewed`` list is malformed, or names a finding that may not be left."""


def _texts(raw: object) -> list[str]:
    """Return the values of ``raw``: the four needed, then the detail."""
    if not is_table(raw) or set(raw) - {OPTIONAL} != set(NEEDED):
        msg = (
            f"each record needs the keys {list(NEEDED)} and may have "
            f"{OPTIONAL!r}, not {raw!r}"
        )
        raise ReviewedError(msg)
    values = [*map(raw.get, NEEDED), raw.get(OPTIONAL, "")]
    texts = [v for v in values if isinstance(v, str)]
    if len(texts) != len(values):
        msg = f"every value of a record must be a string, not {raw!r}"
        raise ReviewedError(msg)
    return texts


@dataclass(frozen=True, slots=True)
class Seen:
    """A finding as a record names it.

    ``key`` is its rule, file and symbol. ``names`` tells it from another
    finding of the same three: its detail up to a ``;``.
    """

    key: FindingKey
    names: str


@dataclass(frozen=True, slots=True)
class Reviewed:
    """One finding left on purpose, and why.

    ``path`` is the file, relative to the folder of the ``pyproject.toml``
    that holds the record. ``detail`` is needed only when several findings
    share the rule, file and symbol: it is the detail of the one meant. What
    follows a ``;`` in a detail is a measure that changes, and names nothing.
    """

    rule: str
    path: str
    symbol: str
    reason: str
    detail: str = ""

    @classmethod
    def from_table(cls, raw: object) -> Self:
        """Validate one ``[[...reviewed]]`` table.

        Raises:
            ReviewedError: it is not a table of ``rule``, ``path``, ``symbol``
                and ``reason`` (and at most ``detail``), each a string, or one
                of ``rule``, ``path`` and ``reason`` is blank. A finding of a
                whole module has an empty ``symbol``.
        """
        record = cls(*_texts(raw))
        named = (
            ("rule", record.rule),
            ("path", record.path),
            ("reason", record.reason),
        )
        blank = [name for name, text in named if not text.strip()]
        if blank:
            msg = f"{record} needs a {blank[0]} that is not blank"
            raise ReviewedError(msg)
        return record

    @property
    def key(self) -> FindingKey:
        """Return the rule, file and symbol of the finding."""
        return (self.rule, self.path, self.symbol)

    @property
    def stem(self) -> str:
        """Return the detail up to a ``;``, as ``Seen.names`` holds a finding's.

        A comment is named by the first ``LINE_CHARS`` characters of its line.
        The detail of any other smell's record names nothing.
        """
        text = self.detail
        if self.rule in _SMELLS:
            text = text.strip()[:LINE_CHARS] if self.rule == _BY_LINE else ""
        return text.partition(";")[0]

    def names(self, seen: Seen) -> bool:
        """Return whether this record names the finding ``seen``."""
        return self.key == seen.key and self.stem in ("", seen.names)

    def __str__(self) -> str:
        """Return ``rule path:symbol``, as messages name the finding."""
        return f"{self.rule} {self.path}:{self.symbol}"


def _mismatch(record: Reviewed, hits: list[str]) -> str:
    """Return what is wrong with ``record``, which names ``hits``, not one finding."""
    if not hits:
        return f"reviewed {record} matches no finding; remove it"
    listed = "; ".join(repr(names) for names in sorted(set(hits)))
    return (
        f"reviewed {record} matches {len(hits)} findings; add detail to name "
        f"one of: {listed}"
    )


@dataclass(frozen=True, slots=True)
class Reviews:
    """The findings one design target leaves out of its count."""

    records: tuple[Reviewed, ...] = ()

    @classmethod
    def parse(cls, raw: object, counted: frozenset[str]) -> Self:
        """Validate a ``reviewed`` list against the rules its target counts.

        Raises:
            ReviewedError: ``raw`` is not a list of records, a record names an
                unknown rule, a Tier 0 rule or a rule the target does not
                count, or two records are the same.
        """
        if not is_list(raw):
            msg = f"reviewed must be a list of records, not {raw!r}"
            raise ReviewedError(msg)
        reviews = cls(tuple(Reviewed.from_table(item) for item in raw))
        for record in reviews.records:
            reviews._require_leavable(record, counted)
        return reviews

    def _require_leavable(self, record: Reviewed, counted: frozenset[str]) -> None:
        known = {str(rule) for rule in Rules} | _SMELLS
        rule = record.rule
        faults = {
            f": unknown rule; known rules are {sorted(known)}": rule not in known,
            f": a {rule} finding is always fixed, never left": rule in Rules.TIER0,
            f": design-advisory does not count {rule}": rule not in counted | _SMELLS,
            " is recorded twice": self._twins(record) > 1,
        }
        fault = next((text for text, wrong in faults.items() if wrong), None)
        if fault is not None:
            msg = f"{record}{fault}"
            raise ReviewedError(msg)

    def _twins(self, record: Reviewed) -> int:
        """Return how many records could name the finding ``record`` names.

        A record with no detail names any finding of its rule, file and
        symbol, so it is a twin of every record of those three.
        """
        return sum(
            other.key == record.key
            and (other.stem == record.stem or "" in (other.stem, record.stem))
            for other in self.records
        )

    def design_names(self) -> frozenset[tuple[FindingKey, str]]:
        """Return what each design record names; smell records leave no count."""
        return frozenset(
            (record.key, record.stem)
            for record in self.records
            if record.rule not in _SMELLS
        )

    def __len__(self) -> int:
        """Return how many design findings are recorded, smells left out."""
        return sum(record.rule not in _SMELLS for record in self.records)

    def covers(self, seen: Seen) -> bool:
        """Return whether a record names the finding ``seen``."""
        return any(record.names(seen) for record in self.records)

    def fault(self, found: Iterable[Seen], scanned: frozenset[str]) -> str | None:
        """Return what is wrong with the first record that names no one finding.

        Only a record of a file in ``scanned`` is held to it: a scan of one
        package says nothing about a record of another. A smell record names no
        design finding, so it is not held to it either.
        """
        every = tuple(found)
        for record in self.records:
            hits = [seen.names for seen in every if record.names(seen)]
            held = record.path in scanned and record.rule not in _SMELLS
            if held and len(hits) != 1:
                return _mismatch(record, hits)
        return None

    def added_since(self, before: Reviews) -> tuple[Reviewed, ...]:
        """Return the records ``before`` did not hold, whatever their reason."""
        old = {(r.key, r.stem) for r in before.records}
        return tuple(r for r in self.records if (r.key, r.stem) not in old)
