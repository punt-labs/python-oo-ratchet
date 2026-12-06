"""Render design findings as an advisory text report or JSON."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.findings import Rules

if TYPE_CHECKING:
    from oo_ratchet.core.domain.design_result import DesignResult


class DesignReport:
    """Group findings by rule, with counts and the most-flagged files."""

    _result: DesignResult

    def __new__(cls, result: DesignResult) -> Self:
        """Bind the design ``result`` that ``to_text`` and ``to_json`` format."""
        self = super().__new__(cls)
        self._result = result
        return self

    def to_json(self) -> str:
        """Return the report as a JSON document."""
        result = self._result
        return json.dumps(
            {
                "advisory": True,
                "files_scanned": result.files,
                "counts": result.counts(),
                "findings": [f.as_dict() for f in result.findings],
                "skipped": [str(p) for p in result.skipped],
            },
            indent=2,
        )

    def to_text(self) -> str:
        """Return the report as grouped, human-readable lines."""
        result = self._result
        lines = [
            (
                f"oo-ratchet design (advisory, never fails): {len(result.findings)} "
                f"finding(s) in {result.files} file(s)"
            ),
        ]
        for rule, count in result.counts().items():
            lines.extend(self._section(rule, count))
        lines.extend(f"\nskipped (unparseable): {p}" for p in result.skipped)
        return "\n".join(lines) + "\n"

    def _section(self, rule: str, count: int) -> list[str]:
        """Return the heading and finding lines of one rule."""
        return [
            f"\n{rule} ({count}): {Rules(rule).description}",
            *(
                f"  {f.path}:{f.line}  {f.symbol}  -- {f.detail}"
                for f in self._result.findings
                if f.rule == rule
            ),
        ]
