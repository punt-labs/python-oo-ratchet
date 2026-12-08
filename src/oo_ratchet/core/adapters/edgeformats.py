"""The on-disk JSON formats of the layers gate: baseline and audit log."""

from __future__ import annotations

import json
from collections import defaultdict

from oo_ratchet.core.domain.edges import EdgeBook, EdgeRecord
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.layer_edges import Edge
from oo_ratchet.core.domain.parsed import as_strings, is_table


class EdgeFormat:
    """``{source: [target, ...]}``, sorted by source, two-space indented."""

    @staticmethod
    def decode(text: str, label: str) -> EdgeBook:
        """Parse baseline JSON read from ``label``, or raise ``StateError``."""
        try:
            loaded = json.loads(text)
        except ValueError as exc:  # JSONDecodeError, or an integer past the digit limit
            msg = f"unreadable layers baseline {label}: {exc}"
            raise StateError(msg) from exc
        modules = EdgeFormat._module_map(loaded)
        if modules is None:
            msg = f"layers baseline {label} must map a module to a list of modules"
            raise StateError(msg)
        edges = (Edge(s, t) for s, targets in modules.items() for t in targets)
        return EdgeBook(frozenset(edges))

    @staticmethod
    def _module_map(loaded: object) -> dict[str, list[str]] | None:
        """Return ``loaded`` as ``{module: [module, ...]}``, or None when it is not."""
        if not is_table(loaded):
            return None
        modules: dict[str, list[str]] = {}
        for source, targets in loaded.items():
            names = as_strings(targets)
            if names is None:
                return None
            modules[source] = names
        return modules

    @staticmethod
    def encode(book: EdgeBook) -> str:
        """Return the file text for ``book``."""
        grouped: defaultdict[str, list[str]] = defaultdict(list)
        for edge in sorted(book.edges):
            grouped[edge.source].append(edge.target)
        return json.dumps(dict(grouped), indent=2) + "\n"


class EdgeAuditFormat:
    """One compact JSON object per line."""

    @classmethod
    def encode(cls, record: EdgeRecord, stamp: str) -> bytes:
        """Return the line for ``record``, stamped ``stamp``, newline-terminated."""
        entry: dict[str, object] = {
            "ts": stamp,
            "commit": record.commit,
            "source": record.source,
            "modules_scanned": record.modules,
            "violations": record.violations,
            "verdict": record.verdict,
            "added": sorted(str(e) for e in record.added),
            "removed": sorted(str(e) for e in record.removed),
            **cls._optional(record),
        }
        return (json.dumps(entry, separators=(",", ":")) + "\n").encode()

    @staticmethod
    def _optional(record: EdgeRecord) -> dict[str, object]:
        """Return the keys written only when they carry something."""
        entry: dict[str, object] = {}
        if record.config_change:
            entry.update(config_change=True, base=record.base)
        if record.retired:
            entry["retired"] = sorted(str(e) for e in record.retired)
        if record.moved:
            entry["moved"] = dict(sorted(record.moved.items()))
        return entry
