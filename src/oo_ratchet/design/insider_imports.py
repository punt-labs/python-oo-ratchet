"""Two modules that import each other's private names: Insider Trading."""

from __future__ import annotations

import ast
import re
from typing import TYPE_CHECKING

from oo_ratchet.core.domain.findings import Finding, Rules
from oo_ratchet.core.domain.layer_imports import LayerImports

from .trading_pairs import is_test_module, mutual_pairs

if TYPE_CHECKING:
    from oo_ratchet.core.domain.modules import Module, ModuleIndex

__all__ = ["import_trading_findings"]

_PRIVATE = re.compile(r"_(?!_)")
"""The start of a private name: one underscore, not two."""

type _Taken = list[tuple[str, int]]
"""Each private name one module imports from another, with the line."""


def import_trading_findings(index: ModuleIndex) -> list[Finding]:
    """Return one finding for each pair of modules of ``index`` that trade.

    Two modules trade when each imports a private name of the other, at the
    top or inside a function. The modules of the tests are left out. The
    finding is on the module that comes first by path.
    """
    names = LayerImports(index)
    modules = {
        names.canonical_name(m): m for m in index.modules() if not is_test_module(m.key)
    }
    taken = _taken(modules, names)
    place = {name: (module.path, 0) for name, module in modules.items()}
    return [
        _finding(modules[first], second, taken[first, second], taken[second, first])
        for first, second in mutual_pairs(taken, place)
    ]


def _taken(
    modules: dict[str, Module], names: LayerImports
) -> dict[tuple[str, str], _Taken]:
    """Return what each of ``modules`` imports in private from each other one."""
    taken: dict[tuple[str, str], _Taken] = {}
    for name, module in modules.items():
        for target, private, line in _private_imports(module, names):
            if target != name and target in modules:
                taken.setdefault((name, target), []).append((private, line))
    return taken


def _private_imports(module: Module, names: LayerImports) -> list[tuple[str, str, int]]:
    """Return the module, name and line of each private name ``module`` imports.

    A private module imported from its package is no private name of it.
    """
    return [
        (target, symbol, node.lineno)
        for node, symbol, target in names.imports(module)
        if isinstance(node, ast.ImportFrom)
        and _PRIVATE.match(symbol)
        and target == names.base(module, node)
    ]


def _finding(first: Module, second: str, taken: _Taken, given: _Taken) -> Finding:
    """Return the finding on ``first``, which trades with the module ``second``."""
    mine = ", ".join(sorted({name for name, _ in taken}))
    theirs = ", ".join(sorted({name for name, _ in given}))
    site = Finding.Site(min(line for _, line in taken), "<module>")
    detail = f"imports {mine} from {second}, which imports {theirs} back"
    return first.finding(Rules.INSIDER_TRADING, site, detail)
