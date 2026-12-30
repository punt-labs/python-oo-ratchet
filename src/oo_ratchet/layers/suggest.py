"""``layers suggest``: print a starter ring table for a human to review."""

from __future__ import annotations

from oo_ratchet.core.domain.exits import Outcome
from oo_ratchet.core.domain.layer_table import LayerTable
from oo_ratchet.core.domain.modules import ModuleIndex
from oo_ratchet.source_set import Source, SourceSelection

from .ring_intent import RingIntent
from .scan import LayersScanError
from .suggest_facts import ConsoleScripts, PackageFacts
from .suggest_lists import RingLists
from .suggest_rules import RingRules
from .suggest_table import ring_table

NO_PYPROJECT = "# No pyproject.toml was found: console scripts were not read."


def suggest_rings(src: Source) -> Outcome:
    """Propose a ring for each module of a package from declared or named intent.

    Reads the package and the nearest pyproject's ``[project.scripts]``,
    ``[tool.oo-ratchet.suggest]`` and fixed-form layers table, if any. It
    returns the table and the reasons as text only and writes no file; the
    exit code is always 0.

    Raises:
        LayersScanError: When a module cannot be parsed or no module is found.
        LayerConfigError: When the pyproject or its suggest table is malformed.
    """
    index = _index(src)
    read = SourceSelection(src).layer_settings()
    nearest = read.path
    scripts = ConsoleScripts(nearest)
    libraries = read.table.io_libraries()
    facts = PackageFacts(index, scripts, libraries).all()
    if not any("." in fact.name for fact in facts):
        raise LayersScanError(f"no modules to check under {src}")
    table = LayerTable.fixed_form(read.table.config())
    intent = RingIntent(table, read.table.ring_names())
    lists = RingLists(RingRules(facts, intent, index.package_name).verdicts())
    missing = () if scripts.found else (NO_PYPROJECT,)
    return Outcome.passed(
        *lists.header(
            index.package_name, libraries.outside(fact.name for fact in facts)
        ),
        *missing,
        *ring_table(list(lists.modules), lists.rings()),
        *lists.notes(),
    )


def _index(src: Source) -> ModuleIndex:
    LayersScanError.require_package(SourceSelection(src))
    index = ModuleIndex(SourceSelection(src))
    if index.skipped:
        names = ", ".join(sorted(str(p) for p in index.skipped))
        raise LayersScanError(f"cannot parse: {names}")
    return index
