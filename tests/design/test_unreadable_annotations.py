"""A quoted annotation Python cannot read is no annotation, not a failed scan."""

from __future__ import annotations

import ast
import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.domain.path_calls import path_calls
from tests.design_runs import design_json

if TYPE_CHECKING:
    from pathlib import Path

_UNREADABLE = {
    "surrogate": r'"\ud800"',
    "too deep": '"' + "-" * 20000 + '1"',
}

_PLACES = {
    "parameter": "def less(names: {0}, more: list[str]):\n    more.pop()\n",
    "method": (
        "class Box:\n    held: {0}\n\n"
        "    def less(self, names: {0}, more: list[str]) -> {0}:\n"
        "        more.pop()\n"
        "        return names.size + self.held.size\n"
    ),
}


@pytest.mark.parametrize("annotation", _UNREADABLE.values(), ids=_UNREADABLE)
@pytest.mark.parametrize("place", _PLACES.values(), ids=_PLACES)
def test_the_rest_of_the_module_is_still_read(
    tmp_path: Path, place: str, annotation: str
) -> None:
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(place.format(annotation))
    rows = json.loads(design_json(root))["findings"]
    changed = [row["symbol"] for row in rows if row["rule"] == "mutable-data"]
    assert [symbol.rpartition(".")[2] for symbol in changed] == ["more"]


@pytest.mark.parametrize("annotation", _UNREADABLE.values(), ids=_UNREADABLE)
def test_it_names_no_path(annotation: str) -> None:
    source = f"from pathlib import Path\ndef f(p: {annotation}):\n    p.read_text()\n"
    assert path_calls(ast.parse(source)) == []
