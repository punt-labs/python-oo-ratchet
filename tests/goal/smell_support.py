"""Parse throwaway source files for the smell shortlist tests."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.source_set import SourceSelection


def index_of(root: Path, **sources: str) -> ModuleIndex:
    """Write each ``name=source`` as ``root/pkg/name.py`` and parse the package."""
    package = root / "pkg"
    package.mkdir(exist_ok=True)
    (package / "__init__.py").write_text("")
    for name, source in sources.items():
        (package / f"{name}.py").write_text(dedent(source))
    return ModuleIndex(SourceSelection(package))
