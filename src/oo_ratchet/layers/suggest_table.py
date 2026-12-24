"""Render ring assignments as a ``[tool.oo-ratchet.layers]`` table."""

from __future__ import annotations

import glob

from .suggest_text import SafeText

ORDER: tuple[str, ...] = ("entry", "adapters", "application", "domain")


def ring_table(modules: list[str], rings: dict[str, str]) -> list[str]:
    """Return the fixed four-layer table for modules already given a ring.

    The lines are TOML: rings in order, entries sorted. ``rings`` is the ring
    of each module that has one.

    The gate matches every entry with ``fnmatchcase``, so ``[``, ``*`` and ``?``
    in a module name are escaped (``glob.escape``) and match only themselves.
    Names are explicit except where a prefix is exact: ``pkg.sub`` and
    ``pkg.sub.*`` are emitted only when every scanned module equal to or under
    ``pkg.sub`` is in the same ring, so the glob claims nothing it should not.
    """
    lines = ["[tool.oo-ratchet.layers]"]
    for ring in ORDER:
        members = {m for m in modules if rings.get(m) == ring}
        entries = _entries(members, modules)
        if not entries:
            lines.append(f"{ring} = []")
            continue
        lines.append(f"{ring} = [")
        lines.extend(f"    {SafeText(e).quoted()}," for e in entries)
        lines.append("]")
    return lines


def _entries(members: set[str], modules: list[str]) -> list[str]:
    """Return the sorted entries of one ring, whose modules are ``members``."""
    out: set[str] = set()
    covered: set[str] = set()
    for name in sorted(members):
        if name in covered:
            continue
        prefix = _exact_prefix(name, members, modules)
        if prefix is None:
            out.add(glob.escape(name))
            continue
        under = _under(prefix, modules)
        covered.update(under)
        out.add(f"{glob.escape(prefix)}.*")
        if prefix in under:
            out.add(glob.escape(prefix))
    return sorted(out)


def _exact_prefix(name: str, members: set[str], modules: list[str]) -> str | None:
    """Return the shortest prefix of ``name`` whose modules are all ``members``."""
    parts = name.split(".")
    for end in range(2, len(parts) + 1):
        prefix = ".".join(parts[:end])
        under = _under(prefix, modules)
        if len(under) > 1 and under <= members:
            return prefix
    return None


def _under(prefix: str, modules: list[str]) -> set[str]:
    return {m for m in modules if m == prefix or m.startswith(prefix + ".")}
