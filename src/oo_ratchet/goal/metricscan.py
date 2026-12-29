"""What the goal gauges need of a scan: a complete tree and one project root."""

from __future__ import annotations

import io
import os
import tokenize
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.source_set import SourceSelection, open_source
from oo_ratchet.sources import Sources

from .metricgauge import CouplingGauge, OoGauge
from .metricgauge import UnscannableSourceError as UnscannableSourceError

if TYPE_CHECKING:
    from oo_ratchet.core.application.goalports import Gauge
    from oo_ratchet.core.domain.goalspec import Target


class ScannedSources:
    """The selected sources as the goal gauges need them: complete, one root.

    The goal table comes from the nearest ``pyproject.toml`` above the source,
    and the root is never below it, so the count and the allowance come from
    one project. A git checkout above that file (a nested package) widens the
    root to the checkout, as the gates do. A nested checkout with no pyproject
    of its own (a submodule) takes the root of the project above it.
    """

    _selection: SourceSelection

    def __new__(cls, selection: SourceSelection) -> Self:
        """Bind the selection the gauges scan."""
        self = super().__new__(cls)
        self._selection = selection
        return self

    def metric_gauges(
        self, oo: Target | None, coupling: Target | None
    ) -> tuple[tuple[Target, Gauge], ...]:
        """Return each declared metric target with its gauge.

        ``oo`` and ``coupling`` are the declared targets; either may be
        ``None``. Nothing is looked up, and no git process starts, unless one
        is declared. Raises ``UnscannableSourceError`` when the selection holds
        no Python file or a directory of it cannot be listed.
        """
        declared = [(oo, OoGauge), (coupling, CouplingGauge)]
        wanted = [(t, g) for t, g in declared if t is not None]
        if not wanted:
            return ()
        self.require_complete()
        root = self.root()
        return tuple((t, gauge(self._selection, root)) for t, gauge in wanted)

    def root(self) -> Path:
        """Return the shallower of the source's git top level and its goal project."""
        pyproject = self._selection.layer_settings(parse=False).path
        anchor = self._selection.anchor
        found = (
            GitRepo.stateless(anchor).root,
            pyproject.parent if pyproject else None,
        )
        candidates = [c for c in found if c is not None]
        return min(candidates, key=lambda c: len(c.parts), default=anchor)

    def require_complete(self) -> None:
        """Raise ``UnscannableSourceError`` for an unlistable directory or no file."""
        unlistable: list[str] = []

        def note(exc: OSError) -> None:
            # A directory a sparse checkout leaves out is listed from the index.
            name = str(exc.filename)
            absent = isinstance(exc, FileNotFoundError)
            if not (absent and Sources.directory(Path(name))):
                unlistable.append(name)

        for root in self._selection.roots:
            for _ in os.walk(root, onerror=note):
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

    def require_tokenizable(self) -> None:
        """Raise ``UnscannableSourceError`` naming every file that does not tokenize.

        ``oo-ratchet suppressions`` over-counts such a file so its total can
        only rise; the goal is stricter and gives no answer, because an
        allowance compared with a guessed count proves nothing.
        """
        broken = sorted(str(p) for p in self._selection.files() if not _tokenizes(p))
        if broken:
            msg = (
                f"cannot tokenize {', '.join(broken)}: "
                "the suppression count would be incomplete"
            )
            raise UnscannableSourceError(msg)


def _tokenizes(path: Path) -> bool:
    """Return whether the suppression scan can tokenize the file at ``path``."""
    try:
        try:
            with open_source(path) as f:
                text = f.read()
        except SyntaxError:
            text = SourceSelection.read_source(path)
        list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError, UnicodeDecodeError):
        return False
    return True
