"""The on-disk JSON formats of a baseline and an audit log."""

from __future__ import annotations

import json
from typing import ClassVar

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.parsed import is_list, is_table
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import Rows


class BaselineFormat:
    """``{path: {metric: number}}``, sorted by path, two-space indented."""

    @classmethod
    def decode(cls, text: str, origin: str) -> Rows:
        """Parse a baseline, failing closed on anything that could fail open.

        A non-dict row would make ``metric not in row`` a substring test, and a
        bool would compare as 0 or 1: both would skip a regression.
        """
        try:
            loaded = json.loads(text)
        except ValueError as exc:  # JSONDecodeError, or an integer past the digit limit
            raise StateError(f"unreadable baseline {origin}: {exc}") from exc
        if not is_table(loaded):
            raise StateError(f"non-dict baseline {origin}")
        rows: Rows = {}
        for path, row in loaded.items():
            if not is_table(row):
                raise StateError(f"non-dict entry in baseline {origin}")
            rows[path] = cls._metrics(row, origin)
        return rows

    @staticmethod
    def _metrics(row: dict[str, object], origin: str) -> dict[str, float]:
        metrics: dict[str, float] = {}
        for name, value in row.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise StateError(f"non-numeric metric in baseline {origin}")
            metrics[name] = value
        return metrics

    @staticmethod
    def encode(rows: Rows) -> str:
        """Return the file text for ``rows``."""
        return json.dumps(dict(sorted(rows.items())), indent=2) + "\n"


class AuditFormat:
    """One compact JSON object per line, key order fixed."""

    HEAD: ClassVar[tuple[str, ...]] = (
        "ts",
        "commit",
        "source",
        "files_scored",
        "files_improved",
        "files_regressed",
        "verdict",
    )
    KNOWN: ClassVar[frozenset[str]] = frozenset({*HEAD, "reason", "deltas", "removed"})

    @classmethod
    def decode(cls, text: str | None) -> tuple[AuditRecord, ...]:
        """Parse every non-blank line, naming the bad line on failure."""
        return tuple(cls._line(ln) for ln in (text or "").splitlines() if ln.strip())

    @classmethod
    def _line(cls, line: str) -> AuditRecord:
        try:
            raw = json.loads(line)
        except ValueError as exc:  # JSONDecodeError, or an integer past the digit limit
            raise StateError(f"malformed audit entry {line[:80]!r}: {exc}") from exc
        except RecursionError as exc:  # nested past the parser's own depth limit
            raise StateError(
                f"malformed audit entry {line[:80]!r}: nested too deeply to parse"
            ) from exc
        if not is_table(raw):
            raise StateError(f"malformed audit entry {line[:80]!r}: not an object")
        try:
            return cls._compared(cls._record(raw))
        except StateError as exc:
            raise StateError(f"malformed audit entry {line[:80]!r}: {exc}") from exc

    @staticmethod
    def _compared(record: AuditRecord) -> AuditRecord:
        """Return ``record`` once its identity is known to be computable.

        A value nested too deeply for ``key()`` would otherwise crash the gate's
        waiver lookup; it fails here as a malformed entry instead.
        """
        try:
            record.key()
        except RecursionError as exc:
            raise StateError("nested too deeply to compare") from exc
        return record

    @classmethod
    def _record(cls, raw: dict[str, object]) -> AuditRecord:
        verdict = raw.get("verdict")
        deltas = cls._deltas(raw.get("deltas"))
        return AuditRecord(
            verdict=verdict if isinstance(verdict, str) else "",
            deltas=deltas,
            files_scored=cls._count(raw, "files_scored"),
            files_improved=cls._count(raw, "files_improved"),
            files_regressed=cls._count(raw, "files_regressed"),
            removed=cls._removed(raw.get("removed")),
            reason=cls._text(raw, "reason"),
            source=cls._text(raw, "source"),
            commit=cls._text(raw, "commit"),
            ts=cls._text(raw, "ts"),
            extra=cls._extra(raw, deltas),
        )

    @classmethod
    def _extra(
        cls, raw: dict[str, object], deltas: dict[str, dict[str, list[float]]]
    ) -> dict[str, object]:
        """Return the unknown keys, and the written ``deltas`` if any were dropped.

        A record's identity and its re-encoded line then read the line as
        written: a dropped marker can neither make a clean waiver look like
        history nor vanish when the log is rewritten.
        """
        extra = {k: v for k, v in raw.items() if k not in cls.KNOWN}
        if "deltas" in raw and raw["deltas"] != deltas:
            extra["deltas"] = raw["deltas"]
        return extra

    @staticmethod
    def _text(entry: dict[str, object], key: str) -> str | None:
        value = entry.get(key)
        if value is None or isinstance(value, str):
            return value
        raise StateError(f"{key!r} must be a string or null")

    @staticmethod
    def _count(entry: dict[str, object], key: str) -> int:
        value = entry.get(key, 0)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        raise StateError(f"{key!r} must be a whole number")

    @staticmethod
    def _removed(raw: object) -> tuple[str, ...]:
        if raw is None:
            return ()
        if is_list(raw) and all(isinstance(item, str) for item in raw):
            return tuple(str(item) for item in raw)
        raise StateError("'removed' must be a list of paths")

    @staticmethod
    def _numbers(raw: list[object]) -> list[float]:
        numbers: list[float] = []
        for item in raw:
            if not isinstance(item, (int, float)) or isinstance(item, bool):
                raise StateError("'deltas' values must be lists of numbers")
            numbers.append(item)
        return numbers

    @classmethod
    def _deltas(cls, raw: object) -> dict[str, dict[str, list[float]]]:
        """Keep the well-formed ``{path: {metric: [numbers]}}`` part of a log.

        A path or metric whose value is not a table or a list (a hand-written
        marker such as ``{"new": true}``) waives nothing: it is dropped, never
        read as a waiver. A list holding a non-number fails closed: repairing it
        could turn a malformed line into a copy of a later waiver and mask it.
        """
        if not is_table(raw):
            return {}
        kept = {path: cls._metrics(metrics) for path, metrics in raw.items()}
        return {path: metrics for path, metrics in kept.items() if metrics}

    @classmethod
    def _metrics(cls, raw: object) -> dict[str, list[float]]:
        """Return one path's ``{metric: [numbers]}``, without non-list values."""
        if not is_table(raw):
            return {}
        return {m: cls._numbers(v) for m, v in raw.items() if is_list(v)}

    @classmethod
    def encode(cls, record: AuditRecord, ts: str) -> str:
        """Return the line for ``record``, stamped ``ts``, newline-terminated."""
        entry: dict[str, object] = {
            "ts": ts,
            "commit": record.commit,
            "source": record.source,
            "files_scored": record.files_scored,
            "files_improved": record.files_improved,
            "files_regressed": record.files_regressed,
            "verdict": record.verdict,
        }
        if record.reason is not None:
            entry["reason"] = record.reason
        entry["deltas"] = record.deltas
        entry["removed"] = sorted(record.removed)
        entry.update(record.extra)
        return json.dumps(entry, separators=(",", ":")) + "\n"
