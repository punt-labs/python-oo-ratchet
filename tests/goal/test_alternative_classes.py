"""The Alternative Classes shortlist: which pairs the advisor is asked to judge."""

from __future__ import annotations

from pathlib import Path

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


SHAPES = """
class Circle:
    {p}x: int
    {p}name: str
    def draw(self): ...

class Square:
    {p}side: int
    {p}label: str
    def paint(self): ...
"""


def test_classes_with_the_same_public_field_types_are_a_pair(tmp_path: Path) -> None:
    (pair,) = alternative_classes(index_of(tmp_path, mod=SHAPES.format(p="")))
    assert (pair.symbol, pair.line) == ("Circle / Square", 2)
    assert "def paint(self)" in pair.excerpt
    assert "same public field types" in pair.hint


def test_private_fields_of_the_same_types_are_not_evidence(tmp_path: Path) -> None:
    assert pairs(tmp_path, mod=SHAPES.format(p="_")) == []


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


def test_the_pairs_with_most_evidence_come_first_and_are_capped(tmp_path: Path) -> None:
    classes = "".join(
        f"class C{n}:\n    a: int\n    b: str\n    def m{n}(self): ...\n"
        for n in range(8)
    )
    mod = classes + "def pick(x: C6 | C7): ...\n"
    found = pairs(tmp_path, mod=mod)
    assert (len(found), found[0]) == (MOST_PAIRS, "C6 / C7")
