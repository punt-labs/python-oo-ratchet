"""A function that reaches through one object into those behind it."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.core.domain.remedies import DESIGN_ADVICE
from tests.design_runs import design_json

if TYPE_CHECKING:
    from pathlib import Path


def scan(tmp_path: Path, source: str, **others: str) -> dict[str, str]:
    """Return the detail of each message-chain finding of a package, by symbol.

    The package holds ``model.py`` with ``source`` and each of ``others``, which
    maps a module name to its source.
    """
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(source)
    for name, text in others.items():
        (root / f"{name}.py").write_text(text)
    rows = json.loads(design_json(root))["findings"]
    found = [row for row in rows if row["rule"] == "message-chain"]
    assert len({row["symbol"] for row in found}) == len(found)
    return {str(row["symbol"]): str(row["detail"]) for row in found}


SHOP = (
    "class Address:\n"
    "    city: str\n"
    "    def lines(self, width: int) -> list[str]: return [self.city[:width]]\n\n"
    "class Customer:\n"
    "    name: str\n"
    "    def address(self) -> Address: return Address()\n\n"
    "class Order:\n"
    "    total: int\n"
    "    def customer(self) -> Customer: return Customer()\n\n"
)
SHIPPING = "class Shipping:\n    _order: Order\n\n"
WEB = (
    "class Profile:\n    name: str\n\n"
    "class User:\n    profile: Profile\n\n"
    "class Session:\n    user: User\n\n"
    "class Request:\n    session: Session\n\n"
)
CITY = "reaches self._order.customer().address().city through Customer and Address"


def test_a_chain_from_a_field_through_two_classes_is_reported(tmp_path: Path) -> None:
    method = "    def city(self): return self._order.customer().address().city\n"
    assert scan(tmp_path, SHOP + SHIPPING + method) == {"Shipping.city": CITY}


def test_a_chain_from_a_parameter_is_reported(tmp_path: Path) -> None:
    function = (
        "def greeting(request: Request): return request.session.user.profile.name\n"
    )
    detail = (
        "reaches request.session.user.profile.name through Session, User and Profile"
    )
    assert scan(tmp_path, WEB + function) == {"greeting": detail}


def test_the_chain_ends_where_the_tree_ends(tmp_path: Path) -> None:
    function = (
        "def greeting(request: Request):\n"
        "    return request.session.user.profile.name.strip().upper()\n"
    )
    detail = (
        "reaches request.session.user.profile.name through Session, User and Profile"
    )
    assert scan(tmp_path, WEB + function) == {"greeting": detail}


def test_arguments_are_left_out_of_the_chain(tmp_path: Path) -> None:
    method = "    def top(self): return self._order.customer().address().lines(72)\n"
    detail = CITY.replace(".city", ".lines(...)")
    assert scan(tmp_path, SHOP + SHIPPING + method) == {"Shipping.top": detail}


def test_one_finding_names_the_longest_chain_of_a_function(tmp_path: Path) -> None:
    function = (
        "def greeting(request: Request):\n"
        "    user = request.session.user.profile\n"
        "    return user, request.session.user.profile.name\n"
    )
    detail = (
        "reaches request.session.user.profile.name through Session, User and Profile"
    )
    assert scan(tmp_path, WEB + function) == {"greeting": detail}


def test_classes_of_other_modules_are_followed(tmp_path: Path) -> None:
    ship = (
        "from .model import Order\n\n"
        + SHIPPING
        + "    def city(self): return self._order.customer().address().city\n"
    )
    assert scan(tmp_path, SHOP, ship=ship) == {"Shipping.city": CITY}


@pytest.mark.parametrize(
    "classes",
    [
        SHOP.replace("-> Customer", "-> 'Customer'"),
        SHOP.replace(
            "    def address(self) -> Address: return Address()\n",
            "    @property\n    def address(self) -> Address: return Address()\n",
        ).replace("address()", "address"),
        SHOP.replace("class Customer:", "class Person:").replace(
            "class Order:", "class Customer(Person):\n    vip: bool\n\nclass Order:"
        ),
    ],
    ids=["quoted", "property", "inherited"],
)
def test_each_way_to_name_a_type_is_followed(tmp_path: Path, classes: str) -> None:
    method = "    def city(self): return self._order.customer().address().city\n"
    if "@property" in classes:
        method = method.replace("address()", "address")
    assert list(scan(tmp_path, classes + SHIPPING + method)) == ["Shipping.city"]


@pytest.mark.parametrize(
    "method",
    [
        "    def who(self): return self._order.customer().name\n",
        "    def where(self): return self._order.customer().address()\n",
        "    def total(self): return self._order.total.bit_length().real\n",
    ],
    ids=["two-hops", "one-class-reached-through", "outside-values"],
)
def test_a_short_chain_is_left_alone(tmp_path: Path, method: str) -> None:
    assert scan(tmp_path, SHOP + SHIPPING + method) == {}


@pytest.mark.parametrize(
    "function",
    [
        "def greeting(request): return request.session.user.profile.name\n",
        "def greeting(request: object): return request.session.user.profile.name\n",
        "def greeting(r: Request | None): return r.session.user.profile.name\n",
        "def greeting(text: str): return text.strip().lower().title().encode()\n",
        "from pathlib import Path\n\ndef top(p: Path): return p.parent.parent.name\n",
        "import os\n\ndef joined(a, b): return os.path.join(a, b).strip().lower()\n",
        (
            "def greeting(request: Request):\n"
            "    request = other()\n"
            "    return request.session.user.profile.name\n"
        ),
        "def greeting(): return Request().session.user.profile.name\n",
    ],
    ids=[
        "no-annotation",
        "object",
        "optional",
        "str",
        "path",
        "module-path",
        "parameter-written-again",
        "no-parameter",
    ],
)
def test_an_unknown_type_is_left_alone(tmp_path: Path, function: str) -> None:
    assert scan(tmp_path, WEB + function) == {}


@pytest.mark.parametrize(
    "classes",
    [
        SHOP.replace("-> Customer", "-> object"),
        SHOP.replace(") -> Customer:", "):"),
        SHOP.replace("-> Address", "-> list[Address]"),
        SHOP.replace("-> Address", "-> Address | None"),
    ],
    ids=["outside-return", "no-return", "container", "optional-return"],
)
def test_an_unknown_hop_ends_the_chain(tmp_path: Path, classes: str) -> None:
    method = "    def city(self): return self._order.customer().address().city\n"
    assert scan(tmp_path, classes + SHIPPING + method) == {}


BUILDER = (
    "from typing import Self\n\n"
    "class Query:\n"
    "    def where(self, clause: str) -> Self: return self\n"
    "    def order(self, key: str) -> 'Query': return self\n"
    "    def limit(self, count: int) -> Query: return self\n"
    "    def rows(self) -> list[str]: return []\n\n"
)


def test_a_fluent_chain_is_left_alone(tmp_path: Path) -> None:
    function = (
        "def recent(query: Query):\n"
        "    return query.where('a').order('b').limit(3).where('c').rows()\n"
    )
    assert scan(tmp_path, BUILDER + function) == {}


def test_a_chain_through_the_class_itself_is_left_alone(tmp_path: Path) -> None:
    source = (
        "class Node:\n"
        "    parent: Node\n"
        "    name: str\n"
        "    def top(self): return self.parent.parent.parent.name\n"
        "    def same(self, other: Node): return other.parent.parent.name\n\n"
        "def top(node: Node): return node.parent.parent.parent.name\n"
    )
    assert scan(tmp_path, source) == {}


def test_a_class_reaching_back_into_itself_is_left_alone(tmp_path: Path) -> None:
    source = (
        "class Leaf:\n    tree: Tree\n    size: int\n\n"
        "class Branch:\n    leaf: Leaf\n\n"
        "class Tree:\n"
        "    branch: Branch\n"
        "    root: Leaf\n"
        "    def size(self): return self.root.tree.branch.leaf\n"
    )
    assert scan(tmp_path, source) == {}


def test_an_enum_member_is_left_alone(tmp_path: Path) -> None:
    source = (
        "from enum import Enum\n\n"
        "class Colour(Enum):\n    RED = 1\n\n"
        "def red(): return Colour.RED.value.real.imag\n"
    )
    assert scan(tmp_path, source) == {}


def test_a_nested_function_is_reported_under_its_own_name(tmp_path: Path) -> None:
    function = (
        "def outer():\n"
        "    def inner(request: Request): return request.session.user.profile.name\n"
        "    return inner\n"
    )
    assert list(scan(tmp_path, WEB + function)) == ["outer.inner"]


def test_the_rule_advises_and_does_not_block() -> None:
    assert Rules.MESSAGE_CHAIN not in Rules.GATE_CAPABLE
    assert Rules.MESSAGE_CHAIN.description
    assert DESIGN_ADVICE["message-chain"].startswith("Ask the first object")
