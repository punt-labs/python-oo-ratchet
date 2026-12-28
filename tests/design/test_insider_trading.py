"""The insider-trading rule: trading private names both ways."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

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


def pairs(tmp_path: Path, source: str) -> list[object]:
    """Return the symbols reported for a module of ``source`` under its header."""
    model = "from __future__ import annotations\n" + textwrap.dedent(source)
    return [row["symbol"] for row in scan(tmp_path, model=model)]


BACK = """
    class Ledger:
        _entries: int

        def refund(self, order: Order) -> None:
            order._total = 0

    class Other:
        _entries: int
"""


@pytest.mark.parametrize(
    "order",
    [
        """
    class Order:
        _total: int

        def keys(self, ledger: Ledger, others: list[Other]) -> None:
            def key(ledger: Other) -> int:
                return ledger._entries
""",
        """
    class Order:
        _total: int
        _ledger: Ledger

        def view(self) -> object:
            class View:
                _ledger: Other

                def show(self) -> int:
                    return self._ledger._entries
""",
    ],
    ids=["nested-function", "nested-class"],
)
def test_a_name_bound_again_inside_is_not_the_methods(
    tmp_path: Path, order: str
) -> None:
    assert pairs(tmp_path, order + BACK) == []


def test_a_bare_underscore_is_no_private_name(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        app='from .i18n import _\n_config = {"title": _}\n',
        i18n="_ = str\n\ndef locale():\n    from .app import _config\n",
    )
    assert rows == []


@pytest.mark.parametrize("folder", [False, True], ids=["compiled", "no-init"])
def test_a_module_the_scan_does_not_know_is_no_private_name(
    tmp_path: Path, *, folder: bool
) -> None:
    modules = {
        "__init__": "from .core import _run\n",
        "core": "from . import _native\n\ndef _run():\n    return _native\n",
    }
    if folder:
        modules["_native/tool"] = "VALUE = 1\n"
    assert scan(tmp_path, **modules) == []


def test_a_local_named_like_a_class_is_not_the_class(tmp_path: Path) -> None:
    source = """
        class token:
            _kind: int

            def use(self, other: parser) -> int:
                return other._depth

        class parser:
            _depth: int

            def loop(self, items: list[object]) -> None:
                for token in items:
                    print(token._kind)
    """
    assert pairs(tmp_path, source) == []


def test_a_base_that_cannot_be_resolved_keeps_the_rule_quiet(tmp_path: Path) -> None:
    source = """
        class Base:
            _size: int

            def grow(self, other: Child) -> None:
                other._extra += 1

        Parent = Base

        class Child(Parent):
            _extra: int

            def shrink(self, other: Base) -> None:
                other._size -= 1
    """
    assert pairs(tmp_path, source) == []


@pytest.mark.parametrize(
    "note", ["Ledger | None", "Optional[Ledger]", '"Ledger | None"']
)
def test_an_optional_parameter_is_followed(tmp_path: Path, note: str) -> None:
    order = f"""
    class Order:
        _total: int

        def post(self, ledger: {note}) -> None:
            ledger._entries = 1
"""
    assert pairs(tmp_path, order + BACK) == ["Order"]


@pytest.mark.parametrize(
    "body",
    [
        "ledger: Ledger = self.make()\n            ledger._entries = 1",
        "ledger = Ledger()\n            ledger._entries = 1",
    ],
    ids=["annotated-local", "constructor"],
)
def test_a_typed_local_is_followed(tmp_path: Path, body: str) -> None:
    order = f"""
    class Order:
        _total: int

        def post(self) -> None:
            {body}
"""
    assert pairs(tmp_path, order + BACK) == ["Order"]


@pytest.mark.parametrize(
    "body",
    [
        (
            "ledger: Ledger\n            ledger = Ledger()"
            "\n            ledger._entries = 1"
        ),
        "Ledger()._entries = 1",
    ],
    ids=["declare-then-assign", "call-result"],
)
def test_a_form_the_rule_does_not_read(tmp_path: Path, body: str) -> None:
    order = f"""
    class Order:
        _total: int

        def post(self) -> None:
            {body}
"""
    assert pairs(tmp_path, order + BACK) == []


@pytest.mark.parametrize(
    "name", ["test/beta", "tests/beta", "test_beta", "beta_test", "conftest"]
)
def test_every_kind_of_test_module_is_left_alone(tmp_path: Path, name: str) -> None:
    dots = name.replace("/", ".")
    back = "from ..alpha import _a" if "/" in name else "from .alpha import _a"
    modules = {"alpha": f"from .{dots} import _b\n_a = 1\n", name: f"{back}\n_b = 1\n"}
    assert scan(tmp_path, **modules) == []


def test_a_parameter_annotated_as_the_class_itself_is_followed(tmp_path: Path) -> None:
    order = """
    class Order:
        _total: int

        def post(self, ledger: type[Ledger]) -> None:
            ledger._entries = 1
"""
    assert pairs(tmp_path, order + BACK) == ["Order"]


def test_two_leading_underscores_alone_are_private_in_an_import(
    tmp_path: Path,
) -> None:
    rows = scan(
        tmp_path,
        first="from .second import __beta\n\ndef __alpha():\n    return 1\n",
        second="from .first import __alpha\n\ndef __beta():\n    return 2\n",
    )
    assert [row["symbol"] for row in rows] == ["<module>"]


def test_a_dunder_is_not_private_in_an_import(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        first="from .second import __version__\n__all__ = []\n",
        second="from .first import __all__\n__version__ = 1\n",
    )
    assert rows == []


def test_a_mangled_attribute_is_not_the_other_classes_field(tmp_path: Path) -> None:
    source = """
        class Order:
            __total: int

            def post(self, ledger: Ledger) -> None:
                ledger.__entries = 1

        class Ledger:
            __entries: int

            def refund(self, order: Order) -> None:
                order.__total = 0
    """
    assert pairs(tmp_path, source) == []


def test_a_comprehension_variable_is_not_a_name_of_the_module(tmp_path: Path) -> None:
    rows = scan(
        tmp_path,
        first="from .second import _beta\n_alpha = 1\n",
        second="from .first import _alpha\n[_beta for _beta in ()]\n",
    )
    assert rows == []


@pytest.mark.parametrize(
    "method",
    [
        "def read(self, cls: Other) -> int:\n            return cls._ledger._entries",
        (
            "@staticmethod\n        def read(cls: Other) -> int:"
            "\n            return cls._ledger._entries"
        ),
    ],
    ids=["later-parameter", "static-method"],
)
def test_an_ordinary_parameter_named_cls_is_not_the_class(
    tmp_path: Path, method: str
) -> None:
    order = f"""
    class Order:
        _total: int
        _ledger: Ledger

        {method}
"""
    assert pairs(tmp_path, order + BACK) == []


@pytest.mark.parametrize(
    "head",
    [
        "@classmethod\n        def post(cls)",
        "def __new__(cls)",
        "def __init_subclass__(cls)",
    ],
)
def test_cls_in_a_class_method_is_the_class(tmp_path: Path, head: str) -> None:
    order = f"""
    class Order:
        _total: int
        _ledger: Ledger

        {head}:
            cls._ledger._entries = 1
"""
    assert pairs(tmp_path, order + BACK) == ["Order"]


def test_a_pair_in_the_adapters_layer_is_reported(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.oo-ratchet.layers]\nentry = ["pkg"]\n'
        'adapters = ["pkg.adapters", "pkg.adapters.*"]\n'
        'application = ["pkg.application"]\ndomain = ["pkg.domain"]\n'
    )
    rows = scan(
        tmp_path,
        **{"adapters/__init__": "", "adapters/order": ORDER, "adapters/ledger": LEDGER},
    )
    assert [row["symbol"] for row in rows] == ["Ledger"]
