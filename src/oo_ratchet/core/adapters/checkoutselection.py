"""Re-aim a source selection at a scratch checkout, keeping every read inside it."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Self

from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.source_set import SourceSelection

from .stablepaths import RepoPaths


class CheckoutError(StateError):
    """The selection cannot be measured in this checkout of the commit."""


class CheckoutSelection:
    """A work-tree selection, found again inside a checkout of another commit.

    Each selected path has the same path, relative to the repository root,
    inside any checkout. Nothing outside the checkout may be read: a link a
    commit holds that resolves elsewhere is refused, while a link that
    resolves inside the checkout is the commit's own content and passes.
    """

    _selection: SourceSelection
    _paths: RepoPaths

    def __new__(cls, selection: SourceSelection, repo: Path) -> Self:
        self = super().__new__(cls)
        self._selection = selection
        self._paths = RepoPaths(repo)
        return self

    def at(self, sha: str, checkout: Path) -> SourceSelection:
        """Return the selection inside ``checkout``, a tree of ``sha``.

        Raises CheckoutError for a missing source directory, a path leaving
        the checkout, or a commit with no pyproject.toml of its own.
        """
        top = checkout.resolve()
        for root in self._selection.roots:
            self._require_inside(self._there(root, checkout), top, sha)
        selection = self._aimed(checkout)
        found = selection.layer_settings(parse=False).path
        if found is None or not found.resolve().is_relative_to(top):
            msg = (
                f"no pyproject.toml at {sha}, so no [tool.oo-ratchet.layers] "
                "table to read"
            )
            raise CheckoutError(msg)
        return selection

    def project_at(self, sha: str, checkout: Path) -> Path | None:
        """Return the nearest pyproject of the selection inside ``checkout``.

        ``None`` when the commit has no pyproject.toml of its own, whatever
        the source directories hold: only the project config is read. Raises
        CheckoutError for a pyproject link that resolves outside the checkout.
        """
        top = checkout.resolve()
        found = self._aimed(checkout).layer_settings(parse=False).path
        if found is None:
            return None
        if found.resolve().is_relative_to(top):
            return found
        lexical = Path(os.path.normpath(found.absolute()))
        if lexical.is_relative_to(checkout.absolute()) or lexical.is_relative_to(top):
            msg = f"{found.name} at {sha} resolves outside its checkout; it is not read"
            raise CheckoutError(msg)
        return None

    def _require_inside(self, root: Path, top: Path, sha: str) -> None:
        if not root.is_dir():
            msg = f"{root.relative_to(top)} is not a directory at {sha}"
            raise CheckoutError(msg)
        self._check(root, top, sha)
        for where, dirs, files in os.walk(root):
            for name in (*dirs, *files):
                path = Path(where) / name
                if path.is_symlink() or name.endswith(".py"):
                    self._check(path, top, sha)

    @staticmethod
    def _check(path: Path, top: Path, sha: str) -> None:
        if not path.resolve().is_relative_to(top):
            shown = path.relative_to(top) if path.is_relative_to(top) else path
            msg = f"{shown} at {sha} resolves outside its checkout; it is not scanned"
            raise CheckoutError(msg)

    def _aimed(self, checkout: Path) -> SourceSelection:
        sel = self._selection
        namespace = sel.namespace
        if namespace is None:
            return SourceSelection(self._there(sel.anchor, checkout))
        project = sel.project
        return SourceSelection.from_roots(
            tuple(self._there(r, checkout) for r in sel.roots),
            namespace,
            None if project is None else self._there(project, checkout),
        )

    def _there(self, path: Path, checkout: Path) -> Path:
        inside = self._paths.relative(path)
        if inside is None:
            msg = (
                f"{path} is not inside the repository: name the package "
                "directory, not a link to the repository root"
            )
            raise CheckoutError(msg)
        return checkout / inside
