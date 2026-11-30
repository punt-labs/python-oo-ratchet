"""Which scanned file each module key of a source selection stands for."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

    from oo_ratchet.source_set import SourceSelection


def scanned_modules(selection: SourceSelection, root: Path) -> dict[str, list[str]]:
    """Map each scanned module's key, bare and package-qualified, to its path.

    The layers gauge names a module ``app.kernel`` while the design gauge names
    it ``kernel``, so both spellings point at the file. Paths are relative to
    ``root``; a file outside it is left out.
    """
    prefix = selection.package_name
    modules: dict[str, list[str]] = {}
    for path in selection.files():
        relative = os.path.relpath(path.absolute(), root)
        if relative.startswith(".."):
            continue
        key = selection.key_for(path)
        qualified = prefix if key == "__init__" else f"{prefix}.{key}"
        for name in (key, qualified):
            modules.setdefault(name, []).append(relative)
    return modules
