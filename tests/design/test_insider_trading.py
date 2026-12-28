"""The insider-trading rule: trading private names both ways."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

from tests.design_runs import design_json


def scan(tmp_path: Path, **modules: str) -> list[dict[str, object]]:
    """Return the insider-trading rows for a package of ``modules``.

    A ``/`` in a module name is a folder.
    """
    root = tmp_path / "pkg"
    root.mkdir()
    for name, source in modules.items():
        path = root / f"{name}.py"
        path.parent.mkdir(exist_ok=True)
        path.write_text(textwrap.dedent(source))
    doc = json.loads(design_json(root))
    return [row for row in doc["findings"] if row["rule"] == "insider-trading"]


ORDER = """
    from __future__ import annotations
    from .ledger import Ledger

    class Order:
        _total: int
        _ledger: Ledger

        def post(self) -> None:
            self._ledger._entries.append(self._total)
"""

LEDGER = """
    from __future__ import annotations
    from .order import Order

    class Ledger:
        _entries: list[int]

        def refund(self, order: Order) -> None:
            order._total = 0
"""


def test_two_classes_that_use_each_others_fields_are_one_finding(
    tmp_path: Path,
) -> None:
    rows = scan(tmp_path, order=ORDER, ledger=LEDGER)
    assert [(row["symbol"], row["detail"]) for row in rows] == [
        ("Ledger", "uses Order._total, and Order uses Ledger._entries")
    ]


def test_a_class_named_directly_counts(tmp_path: Path) -> None:
    source = """
        class Order:
            _count = 0
            _total: int

            def post(self) -> None:
                Ledger._seen += 1

        class Ledger:
            _seen: int

            def reset(self) -> None:
                order = Order()
                order._total = 0
    """
    assert [row["symbol"] for row in scan(tmp_path, model=source)] == ["Order"]


def test_one_direction_is_not_trading(tmp_path: Path) -> None:
    quiet = LEDGER.replace("order._total = 0", "print(order)")
    assert scan(tmp_path, order=ORDER, ledger=quiet) == []


def test_a_private_method_is_not_a_field(tmp_path: Path) -> None:
    ledger = LEDGER.replace("order._total = 0", "order._close()")
    order = ORDER + "\n        def _close(self) -> None: ...\n"
    assert scan(tmp_path, order=order, ledger=ledger) == []


def test_a_class_and_its_own_subclass_may_share_fields(tmp_path: Path) -> None:
    source = """
        class Base:
            _size: int

            def grow(self, other: Child) -> None:
                other._extra += 1

        class Middle(Base):
            pass

        class Child(Middle):
            _extra: int

            def shrink(self, other: Base) -> None:
                other._size -= 1
    """
    assert scan(tmp_path, model=source) == []


def test_use_by_the_tests_alone_is_not_reported(tmp_path: Path) -> None:
    order = """
        class Order:
            _total: int

            def check(self, ledger: "Ledger") -> None:
                print(ledger)
    """
    helper = """
        from ..order import Order
        from ..ledger import Ledger

        class Probe(Order):
            pass
    """
    probe = """
        from ..ledger import Ledger
        from ..order import Order

        def poke(order: Order, ledger: Ledger):
            return order._total, ledger._entries
    """
    ledger = "class Ledger:\n    _entries: list\n"
    rows = scan(
        tmp_path,
        order=order,
        ledger=ledger,
        **{"tests/helper": helper, "tests/probe": probe},
    )
    assert rows == []


def test_two_modules_that_import_each_others_private_names(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        first="""
            from .second import _beta

            _alpha = 1
        """,
        second="""
            _beta = 2

            def use():
                from pkg.first import _alpha
                return _alpha
        """,
    )
    assert [(row["symbol"], row["detail"]) for row in rows] == [
        ("<module>", "imports _beta from pkg.second, which imports _alpha back")
    ]


def test_one_way_and_submodule_imports_are_quiet(tmp_path: Path) -> None:
    assert (
        scan(
            tmp_path,
            __init__="from . import _first\n",
            _first="from . import _second\n_alpha = 1\n",
            _second="from ._first import _alpha\n",
        )
        == []
    )


def test_modules_of_the_tests_are_left_alone(tmp_path: Path) -> None:
    assert (
        scan(
            tmp_path,
            first="from .test_first import _beta\n_alpha = 1\n",
            test_first="from .first import _alpha\n_beta = 2\n",
        )
        == []
    )
