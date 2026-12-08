"""One design request: a plain scan or a shadow comparison, optionally enforced."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.design.gateinput import DesignInput
from oo_ratchet.source_set import Source

logger = logging.getLogger(__name__)


class DesignRun:
    """Scan once, render the report, and name the findings ``design check`` blocks.

    A plain scan blocks nothing. A shadow comparison blocks on each added key of
    a gate-capable rule, read from the documented JSON ``tier0`` and ``tier1``
    ``added`` lists.
    """

    _text: str
    _json: str
    _blocking: list[str]

    def __new__(
        cls, source: Source, layers: Path | None, ref: str | None, *, enforce: bool
    ) -> Self:
        """Scan ``source`` and keep the text, JSON and blocking findings.

        With ``enforce`` the scan compares against ``ref`` and the findings
        it added block.

        Raises:
            ValueError: ``enforce`` is set and ``ref`` is None, or a file in
                either tree is unreadable or unparseable.
            GitError: the source is not in a git repository, ``ref`` has no
                merge base with HEAD, or the base cannot be checked out.
            IncompleteScanError: git refuses the repository (dubious
                ownership, a broken ``.git``).
            LayerConfigError: the layer table is invalid.
        """
        self = super().__new__(cls)
        report = DesignInput.report(
            source, layers, cls._required(ref) if enforce else ref
        )
        self._text = report.to_text()
        self._json = report.to_json()
        self._blocking = cls._added(self._json) if enforce else []
        return self

    @staticmethod
    def _required(ref: str | None) -> str:
        if ref is None:
            msg = "design check needs --base-ref"
            raise ValueError(msg)
        return ref

    @staticmethod
    def _keys(document: str) -> list[dict[str, str]]:
        tiers = json.loads(document)
        return [k for tier in ("tier0", "tier1") for k in tiers[tier]["added"]]

    @classmethod
    def _added(cls, document: str) -> list[str]:
        return [
            f"({k['rule']}, {k['module']}, {k['symbol']})"
            for k in cls._keys(document)
            if k["rule"] in Rules.GATE_CAPABLE
        ]

    def render(self, *, as_json: bool) -> str:
        """Return the report in the requested format."""
        return self._json + "\n" if as_json else self._text

    def status(self) -> int:
        """Return 1 and name the blocking keys on stderr, else 0."""
        if not self._blocking:
            return 0
        logger.info(
            "Design findings enforced: %d added gate-capable", len(self._blocking)
        )
        sys.stderr.write(
            f"oo-ratchet design check: {len(self._blocking)} added "
            f"gate-capable finding(s): {', '.join(self._blocking)}\n"
        )
        return 1
