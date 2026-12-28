"""The Alternative Classes shortlist: which pairs the advisor is asked to judge."""

from __future__ import annotations

from pathlib import Path

import pytest

from oo_ratchet.core.domain.alternative_classes import (
    MOST_PAIRS,
    alternative_classes,
)
from tests.goal.smell_support import index_of

SENDERS = """
class Mailer:
    def send(self, text): ...

class Pager:
    def transmit(self, text): ...
"""


def pairs(root: Path, **sources: str) -> list[str]:
    """Return the pairs shortlisted in a package."""
    return [c.symbol for c in alternative_classes(index_of(root, **sources))]


def test_classes_one_union_accepts_are_a_pair(tmp_path: Path) -> None:
    use = """
    from .senders import Mailer, Pager

    def notify(by: Mailer | Pager): ...
    """
    assert pairs(tmp_path, senders=SENDERS, use=use) == ["Mailer / Pager"]


def test_classes_one_function_chooses_between_are_a_pair(tmp_path: Path) -> None:
    use = """
    from .senders import Mailer, Pager

    def sender(urgent):
        if urgent:
            return Pager()
        return Mailer()
    """
    assert pairs(tmp_path, senders=SENDERS, use=use) == ["Mailer / Pager"]


def test_classes_one_name_is_bound_to_are_a_pair(tmp_path: Path) -> None:
    use = """
    from . import senders

    def notify(urgent):
        out = senders.Pager() if urgent else senders.Mailer()
    """
    assert pairs(tmp_path, senders=SENDERS, use=use) == ["Mailer / Pager"]


def test_classes_sharing_only_field_types_are_not_a_pair(tmp_path: Path) -> None:
    mod = """
    class Circle:
        x: int
        name: str
        def draw(self): ...

    class Square:
        side: int
        label: str
        def paint(self): ...
    """
    assert pairs(tmp_path, mod=mod) == []


def test_a_pair_shows_both_outlines_and_why_it_was_picked(tmp_path: Path) -> None:
    mod = SENDERS + "def notify(by: Mailer | Pager): ...\n"
    (pair,) = alternative_classes(index_of(tmp_path, mod=mod))
    assert (pair.symbol, pair.line) == ("Mailer / Pager", 2)
    assert "def transmit(self, text)" in pair.excerpt
    assert pair.hint == "used in the same position 1 time(s)"


def test_private_fields_show_in_the_outline(tmp_path: Path) -> None:
    mod = """
    class Mailer:
        _host: str
        def send(self, text): ...

    class Pager:
        _number: int
        def transmit(self, text): ...

    def notify(by: Mailer | Pager): ...
    """
    (pair,) = alternative_classes(index_of(tmp_path, mod=mod))
    assert "field: str" in pair.excerpt
    assert "field: int" in pair.excerpt


def test_shared_method_names_and_parents_are_not_alternatives(tmp_path: Path) -> None:
    mod = """
    class Same:
        a: int
        b: str
        def run(self): ...

    class Twin:
        a: int
        b: str
        def run(self): ...

    class Child(Same):
        def walk(self): ...

    class Failed(Exception):
        def why(self): ...

    def pick(x: Same | Twin, y: Same | Child, z: Same | Failed): ...
    """
    assert pairs(tmp_path, mod=mod) == []


def test_the_pairs_used_most_come_first_and_are_capped(tmp_path: Path) -> None:
    classes = "".join(f"class C{n}:\n    def m{n}(self): ...\n" for n in range(8))
    every = " | ".join(f"C{n}" for n in range(8))
    mod = f"{classes}def pick(x: {every}): ...\ndef again(x: C6 | C7): ...\n"
    found = pairs(tmp_path, mod=mod)
    assert (len(found), found[0]) == (MOST_PAIRS, "C6 / C7")


@pytest.mark.parametrize(
    "mod",
    [
        # grandparent and grandchild
        """
        class Grand:
            def run(self): ...
        class Parent(Grand):
            def walk(self): ...
        class Kid(Parent):
            def jump(self): ...
        def pick(x: Grand | Kid): ...
        """,
        # a dotted base
        """
        from . import base

        class Dotted(base.Base):
            def hop(self): ...
        def pick(x: base.Base | Dotted): ...
        """,
        # a subscripted base
        """
        from typing import Generic, TypeVar
        T = TypeVar("T")

        class Box(Generic[T]):
            def run(self): ...
        class Sub(Box[int]):
            def hop(self): ...
        def pick(x: Box | Sub): ...
        """,
        # one sibling has nothing the other lacks
        """
        class Root:
            def run(self): ...
        class Over(Root):
            def run(self): ...
        class More(Root):
            def extra(self): ...
        def pick(x: Over | More): ...
        """,
        # a base outside the tree
        """
        from threading import Thread

        class Mailer(Thread):
            def send(self): ...
        class Pager:
            def transmit(self): ...
        def pick(x: Mailer | Pager): ...
        """,
    ],
)
def test_related_classes_are_not_alternatives(tmp_path: Path, mod: str) -> None:
    base = "class Base:\n    def run(self): ...\n"
    assert pairs(tmp_path, base=base, mod=mod) == []


def test_siblings_each_with_its_own_method_are_alternatives(tmp_path: Path) -> None:
    mod = """
    class Root:
        def run(self): ...
    class Mailer(Root):
        def send(self): ...
    class Pager(Root):
        def transmit(self): ...
    def pick(x: Mailer | Pager): ...
    """
    (pair,) = alternative_classes(index_of(tmp_path, mod=mod))
    assert pair.symbol == "Mailer / Pager"
    assert "def run(self)" in pair.excerpt


def test_interfaces_and_errors_are_left_out_of_pairs(tmp_path: Path) -> None:
    mod = """
    from abc import ABC, abstractmethod
    from typing import Protocol

    class Pr(Protocol):
        def aa(self): ...
    class Ab(ABC):
        @abstractmethod
        def cc(self): ...
    class Con:
        def bb(self): ...
    class BadError(Exception):
        def dd(self): ...
    def pick(x: Pr | Con | Ab | BadError): ...
    """
    assert pairs(tmp_path, mod=mod) == []


def test_a_nested_function_is_read_on_its_own(tmp_path: Path) -> None:
    mod = (
        SENDERS
        + """
def outer():
    def inner():
        return Pager()
    return Mailer()
"""
    )
    assert pairs(tmp_path, mod=mod) == []


def test_a_pair_inside_a_nested_function_counts_once(tmp_path: Path) -> None:
    mod = (
        SENDERS
        + """
def outer():
    def inner(urgent):
        return Pager() if urgent else Mailer()
"""
    )
    (pair,) = alternative_classes(index_of(tmp_path, mod=mod))
    assert pair.hint == "used in the same position 1 time(s)"


@pytest.mark.parametrize(
    "annotation",
    [
        "Union[Mailer, Pager]",
        "typing.Union[Mailer, Pager]",
        "list[Mailer | Pager]",
        "dict[str, Union[Mailer, Pager]]",
        "'Mailer | Pager'",
    ],
)
def test_a_union_written_any_way_is_read(tmp_path: Path, annotation: str) -> None:
    mod = SENDERS + f"def pick(x: {annotation}): ...\n"
    assert pairs(tmp_path, mod=mod) == ["Mailer / Pager"]


def test_a_literal_string_is_not_a_union(tmp_path: Path) -> None:
    mod = SENDERS + "def pick(x: Literal['Mailer | Pager']): ...\n"
    assert pairs(tmp_path, mod=mod) == []


@pytest.mark.parametrize(
    "unreadable",
    [r'"\ud800"', '"' + "-" * 20000 + '1"'],
    ids=["surrogate", "too-deep"],
)
def test_a_quoted_annotation_that_cannot_be_read_is_passed_over(
    tmp_path: Path, unreadable: str
) -> None:
    mod = SENDERS + f"def pick(y: list[{unreadable}], x: Mailer | Pager): ...\n"
    assert pairs(tmp_path, mod=mod) == ["Mailer / Pager"]


@pytest.mark.parametrize("sizes", [(30, 30), (30, 2), (2, 30)])
def test_a_pair_excerpt_is_at_most_20_lines(
    tmp_path: Path, sizes: tuple[int, int]
) -> None:
    mod = "".join(
        f"class {name}:\n"
        + "".join(f"    def {name}_{n}(self): ...\n" for n in range(size))
        for name, size in zip(("A1", "B1"), sizes, strict=True)
    )
    (pair,) = alternative_classes(
        index_of(tmp_path, mod=mod + "def pick(x: A1 | B1): ...\n")
    )
    lines = pair.excerpt.split("\n")
    assert len(lines) <= 20
    assert any(line.startswith("class A1") for line in lines)
    assert any(line.startswith("class B1") for line in lines)
