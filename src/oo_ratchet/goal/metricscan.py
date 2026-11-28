"""What the goal gauges need of a scan: a complete tree and one project root."""

from __future__ import annotations

import io
import os
import tokenize
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.gitrepo import GitRepo

from .metricgauge import CouplingGauge, OoGauge
from .metricgauge import UnscannableSourceError as UnscannableSourceError

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalcheck import Gauge
    from oo_ratchet.core.domain.goalspec import Target
    from oo_ratchet.source_set import SourceSelection


class RepoRoot:
    """The root the gates use: the git top level of the working directory."""

    @staticmethod
    def of_cwd() -> Path:
        """Return the git top level of the cwd, else the cwd.

        Any git failure reads as "not in a repository", exactly as in the gates
        (``GitRepo``), so the goal and the gates score the same tree.
        """
        return GitRepo.stateless(Path.cwd()).root or Path.cwd()


class MetricGauges:
    """The gauges of the declared ``oo`` and ``coupling`` targets.

    Nothing is looked up, and no git process starts, unless one is declared.
    """

    _oo: Target | None
    _coupling: Target | None
    _selection: SourceSelection

    def __new__(
        cls, oo: Target | None, coupling: Target | None, selection: SourceSelection
    ) -> Self:
        self = super().__new__(cls)
        self._oo = oo
        self._coupling = coupling
        self._selection = selection
        return self

    def gauges(self) -> tuple[tuple[Target, Gauge], ...]:
        """Return each declared metric target with its gauge.

        Raises ``UnscannableSourceError`` when the selection holds no Python
        file or a directory of it cannot be listed.
        """
        declared = [(self._oo, OoGauge), (self._coupling, CouplingGauge)]
        wanted = [(t, g) for t, g in declared if t is not None]
        if not wanted:
            return ()
        ScanCompleteness(self._selection).require()
        root = RepoRoot.of_cwd()
        return tuple((t, gauge(self._selection, root)) for t, gauge in wanted)


class ScanCompleteness:
    """Refuse a selection a scan would only half see."""

    _selection: SourceSelection

    def __new__(cls, selection: SourceSelection) -> Self:
        self = super().__new__(cls)
        self._selection = selection
        return self

    def require(self) -> None:
        """Raise ``UnscannableSourceError`` for an unlistable directory or no file."""
        unlistable: list[str] = []
        for root in self._selection.roots:
            for _ in os.walk(
                root, onerror=lambda e: unlistable.append(str(e.filename))
            ):
                pass
        if unlistable:
            msg = (
                f"cannot read {', '.join(sorted(unlistable))}: "
                "the scan would be incomplete"
            )
            raise UnscannableSourceError(msg)
        if not self._selection.files():
            msg = f"no Python files under {self._selection}"
            raise UnscannableSourceError(msg)


class TokenizableSources:
    """Refuse a selection holding a file the suppression scan cannot tokenize.

    ``oo-ratchet suppressions`` over-counts such a file so its total can only
    rise; the goal is stricter and gives no answer, because an allowance
    compared with a guessed count proves nothing.
    """

    _selection: SourceSelection

    def __new__(cls, selection: SourceSelection) -> Self:
        self = super().__new__(cls)
        self._selection = selection
        return self

    def require(self) -> None:
        """Raise ``UnscannableSourceError`` naming every file that does not tokenize."""
        broken = sorted(str(p) for p in self._selection.files() if not self._ok(p))
        if broken:
            msg = (
                f"cannot tokenize {', '.join(broken)}: "
                "the suppression count would be incomplete"
            )
            raise UnscannableSourceError(msg)

    @staticmethod
    def _ok(path: Path) -> bool:
        try:
            try:
                with tokenize.open(path) as f:
                    text = f.read()
            except SyntaxError:
                text = path.read_text(encoding="utf-8")
            list(tokenize.generate_tokens(io.StringIO(text).readline))
        except (tokenize.TokenError, SyntaxError, UnicodeDecodeError):
            return False
        return True


class SourceRoot:
    """The project root of the selected source, where its ignores and goal live."""

    @staticmethod
    def of(selection: SourceSelection) -> Path:
        """Return the git top level of the source, else its pyproject's directory.

        The goal table is read from the nearest pyproject above the source, so
        the count and the allowance come from one project whatever the cwd is.
        """
        top = GitRepo.stateless(selection.anchor).root
        if top is not None:
            return top
        pyproject = selection.layer_settings(parse=False).path
        return pyproject.parent if pyproject else selection.anchor
