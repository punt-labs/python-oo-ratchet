"""One class cut into several subclasses, each built for one call."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.smallclasses import MOVES
from tests.design_runs import design_json


def scan(tmp_path: Path, source: str, **others: str) -> list[dict[str, object]]:
    """Scan a package whose ``model.py`` holds ``source``, with ``others`` beside it."""
    root = tmp_path / "pkg"
    root.mkdir()
    for name, text in {"model": source, **others}.items():
        (root / f"{name}.py").write_text(text)
    rows: list[dict[str, object]] = json.loads(design_json(root))["findings"]
    return rows


def split(rows: list[dict[str, object]]) -> dict[str, str]:
    """Return the detail of each split-class finding, by symbol."""
    found = [row for row in rows if row["rule"] == "split-class"]
    return {str(row["symbol"]): str(row["detail"]) for row in found}


BASE = "class Operation:\n def __init__(self, ledger): self._ledger = ledger\n"
CHECK = (
    "class Check(Operation):\n"
    " def run(self, limit): return sum(self._ledger) <= limit\n"
)
UPDATE = (
    "class Update(Operation):\n def run(self, amount): self._ledger.append(amount)\n"
)
RESET = "class Reset(Operation):\n def run(self): self._ledger.clear()\n"
USE_CHECK = "def check(ledger, limit): return Check(ledger).run(limit)\n"
USE_UPDATE = "def update(ledger, amount): Update(ledger).run(amount)\n"
USE_RESET = "def reset(ledger): Reset(ledger).run()\n"
USES = USE_CHECK + USE_UPDATE + USE_RESET
TEXTBOOK = BASE + CHECK + UPDATE + RESET + USES
UNDER = " under Operation: one class with a method each"


def test_split_class_reports_each_subclass_and_not_the_base(tmp_path: Path) -> None:
    assert split(scan(tmp_path, TEXTBOOK)) == {
        "Check": "built for one call, as are Reset and Update" + UNDER,
        "Update": "built for one call, as are Check and Reset" + UNDER,
        "Reset": "built for one call, as are Check and Update" + UNDER,
    }


def test_split_class_names_one_sibling_in_the_singular(tmp_path: Path) -> None:
    source = BASE + CHECK + UPDATE + USE_CHECK + USE_UPDATE
    assert split(scan(tmp_path, source)) == {
        "Check": "built for one call, as is Update" + UNDER,
        "Update": "built for one call, as is Check" + UNDER,
    }


def test_split_class_names_three_siblings_and_counts_the_rest(tmp_path: Path) -> None:
    names = ("Apply", "Bless", "Close", "Drain", "Empty")
    subclasses = "".join(
        f"class {n}(Operation):\n def {n.lower()}(self): return self._ledger\n"
        for n in names
    )
    users = "".join(f"def {n.lower()}(x): return {n}(x).{n.lower()}()\n" for n in names)
    found = split(scan(tmp_path, BASE + subclasses + users))
    assert found["Apply"] == (
        "built for one call, as are Bless, Close, Drain and 1 more" + UNDER
    )
    assert found["Empty"] == (
        "built for one call, as are Apply, Bless, Close and 1 more" + UNDER
    )


def test_split_class_reports_a_property_read_on_the_spot(tmp_path: Path) -> None:
    total = (
        "class Total(Operation):\n @property\n"
        " def value(self): return sum(self._ledger)\n"
        "def total(ledger): return Total(ledger).value\n"
    )
    found = split(scan(tmp_path, BASE + CHECK + total + USE_CHECK))
    assert sorted(found) == ["Check", "Total"]


@pytest.mark.parametrize(
    "tail",
    [
        "def keep(operation: Operation): return operation\n",
        "def is_one(x): return isinstance(x, Operation)\n",
        "def build(ledger): return Operation(ledger)\n",
        "def build(ledger): return Operation(ledger).describe()\n",
        "def kinds(): return register(Operation)\n",
        "KIND = Operation\n",
    ],
)
def test_split_class_is_quiet_when_the_base_is_used_as_a_type(
    tmp_path: Path, tail: str
) -> None:
    assert split(scan(tmp_path, TEXTBOOK + tail)) == {}


def test_split_class_is_quiet_for_a_template_method(tmp_path: Path) -> None:
    base = BASE + " def run(self): raise NotImplementedError\n"
    assert split(scan(tmp_path, base + CHECK + UPDATE + RESET + USES)) == {}


def test_split_class_does_not_count_a_subclass_that_overrides(tmp_path: Path) -> None:
    base = BASE + " def _step(self): return 0\n"
    check = CHECK + " def _step(self): return 1\n"
    found = split(scan(tmp_path, base + check + UPDATE + RESET + USES))
    assert sorted(found) == ["Reset", "Update"]


@pytest.mark.parametrize(
    "base",
    [
        "from typing import Protocol\nclass Operation(Protocol):\n ledger: list\n",
        (
            "from abc import ABC, abstractmethod\nclass Operation(ABC):\n"
            " @abstractmethod\n def describe(self): ...\n"
        ),
        "class Operation(Exception):\n pass\n",
        "from enum import Enum\nclass Operation(Enum):\n pass\n",
        "from elsewhere import Operation\n",
    ],
)
def test_split_class_is_quiet_for_a_base_that_is_a_type(
    tmp_path: Path, base: str
) -> None:
    assert split(scan(tmp_path, base + CHECK + UPDATE + RESET + USES)) == {}


@pytest.mark.parametrize(
    "unfit",
    [
        (
            "class Check(Operation):\n def run(self, limit): return limit\n"
            "class Bank:\n def __init__(self, ledger): self._check = Check(ledger)\n"
            " def one(self): return self._check.run(1)\n"
            " def two(self): return self._check\n"
        ),
        CHECK + "def check(ledger): return audit(Check(ledger))\n",
        CHECK + "def check(ledger):\n c = Check(ledger)\n return c.run(1), c.run(2)\n",
        CHECK + " def undo(self): return 0\n" + USE_CHECK,
        CHECK + "class Strict(Check):\n pass\n" + USE_CHECK,
        "class Check(Operation, Mixin):\n def run(self, limit): return limit\n"
        + USE_CHECK,
    ],
)
def test_split_class_does_not_count_a_subclass_with_another_use(
    tmp_path: Path, unfit: str
) -> None:
    source = BASE + unfit + UPDATE + RESET + USE_UPDATE + USE_RESET
    assert sorted(split(scan(tmp_path, source))) == ["Reset", "Update"]


def test_split_class_is_quiet_when_one_subclass_qualifies(tmp_path: Path) -> None:
    keep = "def keep(update: Update, reset: Reset): return update, reset\n"
    assert split(scan(tmp_path, TEXTBOOK + keep)) == {}


def filler(lines: int) -> str:
    """Return ``lines`` code lines that define nothing a rule reads."""
    return "".join(f"N{n} = {n}\n" for n in range(lines))


@pytest.mark.parametrize(
    ("lines", "reported"), [(380, ["Check", "Reset", "Update"]), (396, [])]
)
def test_split_class_is_reported_only_when_the_merged_module_fits(
    tmp_path: Path, lines: int, reported: list[str]
) -> None:
    head = "from .base import Operation\n"
    rows = scan(
        tmp_path,
        head + CHECK + UPDATE + RESET + USES,
        base=BASE + filler(lines),
    )
    assert sorted(split(rows)) == reported


def test_split_class_does_not_weigh_the_lines_of_its_own_module(tmp_path: Path) -> None:
    assert sorted(split(scan(tmp_path, TEXTBOOK + filler(396)))) == [
        "Check",
        "Reset",
        "Update",
    ]


def test_split_class_is_quiet_when_two_classes_share_the_base_name(
    tmp_path: Path,
) -> None:
    other = "class Operation:\n def cut(self): return 1\n"
    assert split(scan(tmp_path, TEXTBOOK, other=other)) == {}


def test_split_class_does_not_count_a_subclass_whose_name_is_shared(
    tmp_path: Path,
) -> None:
    other = "class Check:\n def __init__(self, x): self._x = x\n"
    assert sorted(split(scan(tmp_path, TEXTBOOK, other=other))) == ["Reset", "Update"]


def test_split_class_is_the_only_small_class_rule_for_its_classes(
    tmp_path: Path,
) -> None:
    rows = scan(tmp_path, TEXTBOOK)
    found = {(row["symbol"], row["rule"]) for row in rows if row["rule"] in MOVES}
    assert found == {
        ("Check", "split-class"),
        ("Update", "split-class"),
        ("Reset", "split-class"),
    }


def test_split_class_is_gate_capable_and_follows_hollow_class() -> None:
    order = list(MOVES)
    rules = list(Rules.ordered())
    assert Rules.SPLIT_CLASS in Rules.GATE_CAPABLE
    assert order.index(Rules.SPLIT_CLASS) == order.index(Rules.HOLLOW_CLASS) + 1
    assert rules.index(Rules.SPLIT_CLASS) == rules.index(Rules.HOLLOW_CLASS) + 1
    assert MOVES[Rules.SPLIT_CLASS] == (
        "merge it and its siblings into one class, a method each"
    )
    assert Rules.SPLIT_CLASS.description == (
        "one class cut into several subclasses, each built for one call"
    )


HELPED = (
    "class Check(Operation):\n"
    " def run(self, limit): return self._sum() <= limit\n"
    " def _sum(self): return sum(self._ledger)\n"
)


def test_split_class_is_quiet_when_a_helper_leaves_one_sibling(tmp_path: Path) -> None:
    source = BASE + HELPED + UPDATE + USE_CHECK + USE_UPDATE
    assert split(scan(tmp_path, source)) == {}


def test_split_class_names_only_the_siblings_that_qualify(tmp_path: Path) -> None:
    assert split(scan(tmp_path, BASE + HELPED + UPDATE + RESET + USES)) == {
        "Update": "built for one call, as is Reset" + UNDER,
        "Reset": "built for one call, as is Update" + UNDER,
    }


@pytest.mark.parametrize(
    "extra",
    [
        " def __init__(self, ledger): self._ledger = list(ledger)\n",
        " @property\n def _size(self): return len(self._ledger)\n",
        " @staticmethod\n def _zero(): return 0\n",
        " @classmethod\n def _make(cls): return 0\n",
    ],
)
def test_split_class_does_not_count_a_subclass_with_a_second_method(
    tmp_path: Path, extra: str
) -> None:
    source = BASE + CHECK + extra + UPDATE + RESET + USES
    assert sorted(split(scan(tmp_path, source))) == ["Reset", "Update"]


def test_split_class_counts_a_subclass_with_fields_and_constants(
    tmp_path: Path,
) -> None:
    check = (
        'class Check(Operation):\n """Check the ledger."""\n'
        " LIMIT = 3\n _seen: int\n"
        " def run(self, limit): return sum(self._ledger) <= limit\n"
    )
    source = BASE + check + UPDATE + RESET + USES
    assert sorted(split(scan(tmp_path, source))) == ["Check", "Reset", "Update"]


@pytest.mark.parametrize("mark", ["\f", "\x0b", "\x1c", "\x85", "\u2028"])
def test_split_class_counts_lines_as_the_parser_does(tmp_path: Path, mark: str) -> None:
    # str.splitlines breaks a line at each of these; the parser does not.
    away = f"from .model import Operation\n\f\nX = '{mark}'\n" + CHECK + UPDATE
    found = split(scan(tmp_path, BASE + USE_CHECK + USE_UPDATE, away=away))
    assert sorted(found) == ["Check", "Update"]


@pytest.mark.parametrize(
    "other",
    [
        "import thirdparty\n\n"
        + (CHECK + UPDATE).replace("(Operation)", "(thirdparty.Operation)"),
        "from thirdparty import Operation\n\n" + CHECK + UPDATE,
    ],
)
def test_split_class_leaves_subclasses_of_an_outside_base_of_the_same_name(
    tmp_path: Path, other: str
) -> None:
    rows = scan(tmp_path, BASE, other=other + USE_CHECK + USE_UPDATE)
    assert split(rows) == {}


def test_split_class_follows_a_base_imported_from_the_tree(tmp_path: Path) -> None:
    other = "from .model import Operation\n\n" + CHECK + UPDATE
    rows = scan(tmp_path, BASE, other=other + USE_CHECK + USE_UPDATE)
    assert sorted(split(rows)) == ["Check", "Update"]


GENERIC = "class Operation[T]:\n def __init__(self, ledger): self._ledger = ledger\n"


@pytest.mark.parametrize(
    ("base", "subclasses"),
    [
        (GENERIC, (CHECK + UPDATE).replace("(Operation)", "(Operation[int])")),
        (BASE, (CHECK + UPDATE).replace("(Operation)", "(model.Operation[int])")),
    ],
    ids=["same-module", "another-module"],
)
def test_split_class_reports_subclasses_of_a_base_with_a_type_argument(
    tmp_path: Path, base: str, subclasses: str
) -> None:
    uses = USE_CHECK + USE_UPDATE
    here = "model.Operation" not in subclasses
    source = base + subclasses + uses if here else base
    other = "" if here else "from . import model\n\n" + subclasses + uses
    assert sorted(split(scan(tmp_path, source, other=other))) == ["Check", "Update"]
