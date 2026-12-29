"""The set of source files a gate reads, independent of physical layout.

The module keeps its name: the layers baseline holds its import edges by module.
"""

from __future__ import annotations

import os.path
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Self, TextIO

from .core.adapters import layertablefile
from .core.adapters.commithistory import read_history
from .core.adapters.layertablefile import LayerRead
from .core.adapters.sparse import SparseCheckout
from .core.domain.parsing import parse_module
from .sources import Sources

if TYPE_CHECKING:
    import ast

    from .core.domain.cochange import CoChanges

type Source = Path | SourceSelection


def parts_to_key(parts: tuple[str, ...]) -> str:
    """Retain the original initializer and dotted-key naming rules."""
    if len(parts) == 1:
        return parts[0]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def parse_source(path: Path) -> ast.Module:
    """Return the syntax tree of the Python file ``path``.

    Reads as ``SourceSelection.read_source`` does; raises ``SyntaxError`` as
    ``parsing.parse_module`` does.
    """
    return parse_module(Sources.text(path), str(path))


def open_source(path: Path) -> TextIO:
    """Open the Python file ``path`` under its coding cookie."""
    return Sources.opened(path)


class SourceSelection:
    """Resolve one legacy target or the physical portions of one namespace."""

    _target: Path | Sources
    _sparse: tuple[SparseCheckout, ...]

    def __new__(cls, target: Path | Sources | Self) -> Self:
        """Wrap ``target``; a ``SourceSelection`` is returned as it is."""
        if isinstance(target, cls):
            return target
        self = super().__new__(cls)
        self._target = target._target if isinstance(target, SourceSelection) else target
        self._sparse = tuple(map(SparseCheckout, Sources.portions(self._target)))
        return self

    @classmethod
    def from_roots(
        cls, roots: tuple[Path, ...], namespace: str, project: Path | None = None
    ) -> Self:
        """Resolve and validate namespace portions once at the caller boundary."""
        return cls(Sources(roots, namespace, project))

    @staticmethod
    def path(target: Source) -> Path:
        """Return the physical anchor without changing legacy Path spelling."""
        return target.anchor if isinstance(target, SourceSelection) else target

    def select[T](
        self, legacy: Callable[[Path], T], namespace: Callable[[Sources], T]
    ) -> T:
        """Apply ``legacy`` to a lone path or ``namespace`` to its portions."""
        target = self._target
        return namespace(target) if isinstance(target, Sources) else legacy(target)

    def history(self) -> CoChanges:
        """Return which commits changed each selected file, when git can say."""
        return read_history(self.anchor, self.files())

    def layer_settings(
        self, override: Path | None = None, *, parse: bool = True
    ) -> LayerRead:
        """Read ``override`` or the nearest pyproject above the config anchor.

        With ``parse=False`` only the file is located; its table is empty.
        """
        anchor = self.project or Sources.path(self._target)
        return layertablefile.read(anchor, override, parse=parse)

    @property
    def target(self) -> Path | Sources:
        """Return the legacy path or the namespace portions, as selected."""
        return self._target

    @property
    def anchor(self) -> Path:
        """Return the common physical ancestor of the selection."""
        return Sources.path(self._target)

    @property
    def roots(self) -> tuple[Path, ...]:
        """Return the real portions, never a merged or synthetic source tree."""
        return Sources.portions(self._target)

    @property
    def namespace(self) -> str | None:
        """Return the explicit namespace, absent in legacy mode."""
        return self._target.namespace if isinstance(self._target, Sources) else None

    @property
    def project(self) -> Path | None:
        """Return the configured project anchor when supplied."""
        return self._target.project if isinstance(self._target, Sources) else None

    @property
    def configured(self) -> bool:
        """Return whether a command run here with no source selects the same."""
        return isinstance(self._target, Sources) and self._target.configured

    @property
    def config_anchor(self) -> Path:
        """Return where ancestor configuration discovery starts."""
        return self.project or self.anchor

    @property
    def package_name(self) -> str:
        """Return the import name of the package, whatever the cwd.

        ``.`` from inside the package, ``../pkg`` and an absolute path all
        name ``pkg``: the name comes from the normalized absolute anchor (not
        resolved, so a symlinked package keeps the name it was given).
        """
        return self.namespace or Path(os.path.normpath(self.anchor.absolute())).name

    @property
    def file(self) -> Path | None:
        """Return a legacy single-file target, never a namespace directory."""
        return (
            self._target
            if isinstance(self._target, Path) and self._sparse[0].holds_file()
            else None
        )

    @property
    def start_dir(self) -> Path | None:
        """Return a directory suitable for Git discovery, if one exists."""
        return self.anchor if self.anchor.is_dir() else None

    def files(self) -> list[Path]:
        """Return each selected Python file once in stable physical-path order."""
        return Sources.files(self._target)

    def relative_path(self, path: Path) -> Path:
        """Return a path relative to its owning source portion."""
        root = (
            self._target.owner(path)
            if isinstance(self._target, Sources)
            else self.anchor
        )
        return path.relative_to(root)

    def key_for(self, path: Path) -> str:
        """Return the stable namespace-relative module identity."""
        return parts_to_key(self.relative_path(path).with_suffix("").parts)

    def contains(self, component: str) -> bool:
        """Return whether any selected portion owns this component directory."""
        roots = Sources.portions(self._target)
        return any(
            (root / component).is_dir() or sparse.directories(root / component)
            for root, sparse in zip(roots, self._sparse, strict=True)
        )

    @staticmethod
    def read_source(path: Path) -> str:
        """Return the UTF-8 text of the Python file ``path``.

        A file that cannot be read or decoded raises ``IncompleteScanError``.
        """
        return Sources.text(path)

    def package_dirs(self) -> list[Path]:
        """Return non-root regular packages from the selected portions."""
        return [
            p.parent
            for p in self.files()
            if p.name == "__init__.py" and self.key_for(p) != "__init__"
        ]

    def inside(self, root: Path) -> bool:
        """Require every portion, not just their lexical anchor, inside the repo."""
        repo = root.resolve()
        return all(
            path.resolve().is_relative_to(repo)
            for path in Sources.portions(self._target)
        )

    @property
    def flat(self) -> bool:
        """Return whether the selection is a folder of scripts, not a package.

        A root ``__init__.py`` or a declared namespace makes it a package.
        Only in a flat folder does Python find a bare ``import sibling`` next
        to the script that writes it.
        """
        target = self._target
        if not isinstance(target, Path):
            return False
        init = target / "__init__.py"
        return not (init.is_file() or init in self._sparse[0].files())

    def __str__(self) -> str:
        return str(self._target)
