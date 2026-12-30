"""The source forms a ring suggestion and a dynamic import are read from."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from oo_ratchet.core.adapters import layertablefile
from oo_ratchet.core.domain.layer_config import LayerConfig, LayerConfigError
from oo_ratchet.core.domain.layer_table import LayerTable
from oo_ratchet.layers.dynamic import DynamicImports
from oo_ratchet.layers.ring_intent import RingIntent
from oo_ratchet.layers.suggest_facts import ConsoleScripts
from oo_ratchet.layers.suggest_values import Intent, ModuleFacts


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ("import_module('pkg.a')", ["pkg.a"]),
        ("importlib.import_module(name='pkg.a')", ["pkg.a"]),
        ("__import__('pkg.a')", ["pkg.a"]),
        ("import_module('.a', 'pkg')", ["pkg.a"]),
        ("import_module('.a', package='pkg')", ["pkg.a"]),
        ("import_module('.a')", []),
        ("import_module('...a', 'pkg')", []),
        ("__import__('.a', 'pkg')", []),
        ("import_module('other')", []),
        ("import_module(name)", []),
        ("import_module()", []),
        ("from importlib import import_module as go\ngo('pkg.a')", ["pkg.a"]),
        ("from importlib import reload as go\ngo('pkg.a')", []),
        ("go = other = importlib.import_module\nother('pkg.a')", ["pkg.a"]),
        ("go = import_module\nrun = go\nrun('pkg.a')", ["pkg.a"]),
        ("go = other\ngo('pkg.a')", []),
        ("x.go = import_module\ngo('pkg.a')", []),
        ("table[0]('pkg.a')", []),
    ],
)
def test_a_literal_dynamic_import_is_found(source: str, found: list[str]) -> None:
    targets = DynamicImports(ast.parse(source), {"pkg.a"}).targets()
    assert [module for _, _, module in targets] == found


_DISAGREE = "declarations disagree: __ring__ domain, [tool.oo-ratchet.layers] entry"
_BAD = "__ring__ must be a string literal"


@pytest.mark.parametrize(
    ("marker", "problem", "tabled", "intent"),
    [
        (None, None, None, None),
        (None, None, "entry", Intent("entry", "[tool.oo-ratchet.layers]")),
        ("domain", None, None, Intent("domain", "__ring__ marker")),
        ("domain", None, "domain", Intent("domain", "__ring__ marker")),
        ("domain", None, "entry", Intent(None, _DISAGREE)),
        (None, _BAD, "entry", Intent(None, _BAD)),
    ],
)
def test_the_marker_and_the_layers_table_are_reconciled(
    marker: str | None, problem: str | None, tabled: str | None, intent: Intent | None
) -> None:
    fact = ModuleFacts("pkg.a", (), (), (), marker=marker, marker_problem=problem)
    table = LayerConfig({tabled: ["pkg.a"]}) if tabled else None
    assert RingIntent(table, {}).of(fact, "pkg") == intent


def test_no_pyproject_names_no_script_and_no_ring() -> None:
    assert not ConsoleScripts(None).found
    assert ConsoleScripts(None).scripts("pkg.a") == []
    assert LayerTable({}, "none").ring_names() == {}


def test_a_broken_pyproject_is_refused_by_both_readers(tmp_path: Path) -> None:
    broken = tmp_path / "pyproject.toml"
    broken.write_text("[project\n", encoding="utf-8")
    with pytest.raises(LayerConfigError, match="cannot read"):
        ConsoleScripts(broken)
    with pytest.raises(LayerConfigError, match="cannot read"):
        layertablefile.read(tmp_path)
