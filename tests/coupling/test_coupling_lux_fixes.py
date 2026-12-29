"""Lux coupling fixes: order-independent cycle detection and LCOM exemptions."""

from __future__ import annotations

from pathlib import Path
from typing import cast

from oo_ratchet.coupling.graph import ImportGraph
from oo_ratchet.coupling.trees import score_path

_HEADER = "from __future__ import annotations\n\n\n"


class TestCycleMembers:
    """Every node of every cycle is reported, whatever the walk order."""

    def test_three_node_cycle_reports_all_members(self) -> None:
        graph = ImportGraph({"A": {"B", "C"}, "B": {"A"}, "C": {"B"}})
        assert graph.cycle_members() == {"A", "B", "C"}

    def test_two_node_cycle_excludes_bystander(self) -> None:
        graph = ImportGraph({"X": {"Y"}, "Y": {"X"}, "Z": set()})
        assert graph.cycle_members() == {"X", "Y"}

    def test_acyclic_graph(self) -> None:
        assert (
            ImportGraph({"P": {"Q"}, "Q": {"R"}, "R": set()}).cycle_members() == set()
        )

    def test_self_loop(self) -> None:
        assert ImportGraph({"S": {"S"}}).cycle_members() == {"S"}

    def test_disjoint_cycles(self) -> None:
        edges = {"A": {"B"}, "B": {"A"}, "C": {"D"}, "D": {"C"}, "E": set()}
        assert ImportGraph(edges).cycle_members() == {"A", "B", "C", "D"}

    def test_long_chain_does_not_recurse(self) -> None:
        edges = {f"m{i}": {f"m{i + 1}"} for i in range(5000)}
        edges["m5000"] = {"m0"}
        assert len(ImportGraph(edges).cycle_members()) == 5001


_PLAIN = (
    f"{_HEADER}class Store:\n"
    "    def __new__(cls) -> Store:\n"
    "        self = super().__new__(cls)\n"
    "        self._a = 1\n"
    "        self._b = 2\n"
    "        return self\n\n"
    "    def use_a(self) -> int:\n"
    "        return self._a\n\n"
    "    def use_b(self) -> int:\n"
    "        return self._b\n"
)
_BASEMODEL = (
    f"{_HEADER}from pydantic import BaseModel\n\n\n"
    "class Widget(BaseModel):\n"
    "    label: str\n"
    "    tone: str\n\n"
    "    def render(self) -> str:\n"
    "        return self.label\n\n"
    "    def shout(self) -> str:\n"
    "        return self.tone.upper()\n"
)
_FROZEN = (
    f"{_HEADER}from dataclasses import dataclass\n\n\n"
    "@dataclass(frozen=True)\n"
    "class Point:\n"
    "    x: int\n"
    "    y: int\n\n"
    "    def left(self) -> int:\n"
    "        return self.x\n\n"
    "    def top(self) -> int:\n"
    "        return self.y\n"
)
_MARKER = (
    f"{_HEADER}class Separator:\n"
    "    __slots__ = ()\n\n"
    "    def label(self) -> str:\n"
    '        return "---"\n\n'
    "    def item_id(self) -> str:\n"
    '        return ""\n'
)
_SETATTR = (
    f"{_HEADER}class Coord:\n"
    "    __slots__ = ('_x', '_y')\n\n"
    "    def __new__(cls, x: int, y: int) -> Coord:\n"
    "        self = super().__new__(cls)\n"
    '        object.__setattr__(self, "_x", x)\n'
    '        object.__setattr__(self, "_y", y)\n'
    "        return self\n\n"
    "    def use_x(self) -> int:\n"
    "        return self._x\n\n"
    "    def use_y(self) -> int:\n"
    "        return self._y\n"
)


def _max_lcom(tmp_path: Path, sources: dict[str, str]) -> dict[str, float]:
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    for stem, src in sources.items():
        (pkg / f"{stem}.py").write_text(src)
    scorer = score_path(pkg, tmp_path)
    return {
        Path(str(r["file"])).stem: cast("float", r["max_lcom"])
        for r in scorer.results
        if "max_lcom" in r
    }


def test_data_shapes_and_stateless_values_are_exempt(tmp_path: Path) -> None:
    lcom = _max_lcom(
        tmp_path,
        {
            "widget": _BASEMODEL,
            "point": _FROZEN,
            "sep": _MARKER,
            "store": _PLAIN,
            "coord": _SETATTR,
        },
    )
    assert lcom["widget"] == 0.0
    assert lcom["point"] == 0.0
    assert lcom["sep"] == 0.0
    assert lcom["store"] > 0.0
    assert lcom["coord"] > 0.0


_FORMAT = (
    "from enum import StrEnum\n\n\n"
    "class Format(StrEnum):\n"
    "    PLAYLIST = 'playlist'\n"
    "    PODCAST = 'podcast'\n\n"
    "    @property\n"
    "    def pool_size(self) -> int:\n"
    "        return _POOL[self]\n\n"
    "    @property\n"
    "    def label(self) -> str:\n"
    "        return _LABEL[self]\n\n\n"
    "_POOL = {Format.PLAYLIST: 12, Format.PODCAST: 6}\n"
    "_LABEL = {Format.PLAYLIST: 'music', Format.PODCAST: 'podcast'}\n"
)
"""An enum whose two lookups use the member itself, as vox's ``Format`` does."""

_PLANET = (
    "import enum\n\n\n"
    "class Planet(enum.Enum):\n"
    "    EARTH = (5.97, 6.37)\n\n"
    "    def __init__(self, mass: float, radius: float) -> None:\n"
    "        self._mass = mass\n"
    "        self._radius = radius\n\n"
    "    def heavy(self) -> bool:\n"
    "        return self._mass > 1\n\n"
    "    def wide(self) -> bool:\n"
    "        return self._radius > 1\n"
)
"""An enum that stores fields is measured as any class that stores them."""


def test_an_enum_that_stores_nothing_has_no_cohesion_score(tmp_path: Path) -> None:
    """Its members are the values; there are no fields for methods to share."""
    sources = {
        "format": _FORMAT,
        "dotted": _FORMAT.replace("from enum import StrEnum", "import enum").replace(
            "(StrEnum)", "(enum.StrEnum)"
        ),
        "flag": _FORMAT.replace("StrEnum", "IntFlag"),
        "repr": _FORMAT.replace("import StrEnum", "import ReprEnum").replace(
            "(StrEnum)", "(str, ReprEnum)"
        ),
    }
    lcom = _max_lcom(tmp_path, sources)
    assert {name: lcom[name] for name in sources} == dict.fromkeys(sources, 0.0)


_COIN = (
    "from enum import Enum\n\n\n"
    "class Coin(Enum):\n"
    "    PENNY = (1, 'one cent', 'copper')\n\n"
    "    def __new__(cls, value, label, metal):\n"
    "        obj = object.__new__(cls)\n"
    "        obj._value_ = value\n"
    "        obj.label = label\n"
    "        obj.metal = metal\n"
    "        return obj\n\n"
    "    def describe(self) -> str:\n"
    "        return self.label.upper()\n\n"
    "    def material(self) -> str:\n"
    "        return self.metal.upper()\n"
)
"""An enum whose ``__new__`` stores a field per member, as the enum docs show."""

_MIXED = (
    "from dataclasses import dataclass\nfrom enum import Enum\n\n\n"
    "@dataclass(frozen=True)\n"
    "class Body:\n"
    "    mass: float\n"
    "    radius: float\n\n\n"
    "class Planet(Body, Enum):\n"
    "    EARTH = (1.0, 2.0)\n\n"
    "    def heavy(self) -> bool:\n"
    "        return self.mass > 1\n\n"
    "    def wide(self) -> bool:\n"
    "        return self.radius > 1\n"
)
"""An enum whose fields come from a base it mixes in."""

_OWN_FLAG = (
    "from . import flags\n\n\n"
    "class BoolFlag(flags.Flag):\n"
    "    def parse(self, raw: str) -> bool:\n"
    "        return raw == self._name\n\n"
    "    def describe(self) -> str:\n"
    "        return str(self._default)\n"
)
"""A project class whose base is only named like an enum."""


def test_an_enum_whose_methods_read_fields_keeps_its_cohesion_score(
    tmp_path: Path,
) -> None:
    """Only an enum whose methods name no field of ``self`` is left out."""
    sources = {
        "planet": _PLANET,
        "coin": _COIN,
        "mixed": _MIXED,
        "own": _OWN_FLAG,
        "flags": "class Flag:\n    pass\n",
    }
    lcom = _max_lcom(tmp_path, sources)
    assert lcom["planet"] > 0.0
    assert {name: lcom[name] for name in ("coin", "mixed", "own")} == {
        # ``__new__`` stores ``label`` and ``metal`` on ``obj``: it shares a field
        # with ``describe`` and with ``material``, which share none (1 of 3 pairs).
        "coin": 0.333,
        "mixed": 1.0,
        "own": 1.0,
    }
