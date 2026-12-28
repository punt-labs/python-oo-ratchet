"""The Mysterious Name shortlist: which names the advisor is asked to judge."""

from __future__ import annotations

from pathlib import Path

from oo_ratchet.core.domain.mysterious_names import MOST_NAMES, mysterious_names
from tests.goal.smell_support import index_of


def symbols(root: Path, source: str) -> list[str]:
    """Return the symbols shortlisted in one module."""
    return [c.symbol for c in mysterious_names(index_of(root, mod=source).modules())]


def test_short_and_vague_names_are_shortlisted(tmp_path: Path) -> None:
    found = symbols(
        tmp_path,
        """
        def load_rows(fh):
            data = fh.read()
            return data
        """,
    )
    assert sorted(found) == ["load_rows.data", "load_rows.fh"]


def test_loop_and_comprehension_names_are_left_alone(tmp_path: Path) -> None:
    found = symbols(
        tmp_path,
        """
        def add_all(rows):
            total = [r for r in rows]
            for x in rows:
                y = x + 1
                total.append(y)
            while total:
                z = total.pop()
            return total
        """,
    )
    assert found == []


def test_a_function_named_without_a_verb_is_shortlisted(tmp_path: Path) -> None:
    found = symbols(
        tmp_path,
        """
        def the_summary():
            return 1

        def build_report():
            return 2

        def from_text():
            return 3

        class Box:
            @property
            def size(self):
                return 1

            def __len__(self):
                return 1

            def standings(self):
                return []
        """,
    )
    assert sorted(found) == ["Box.standings", "the_summary"]


def test_each_name_is_reported_once_with_its_place(tmp_path: Path) -> None:
    (found,) = mysterious_names(
        index_of(
            tmp_path,
            mod="""
            def read_one(path):
                tmp = path
                tmp = tmp.strip()
                return tmp
            """,
        ).modules()
    )
    assert (found.symbol, found.line, found.path.name) == ("read_one.tmp", 3, "mod.py")
    assert "tmp = tmp.strip()" in found.excerpt


def test_the_list_is_capped_and_every_kind_keeps_a_place(tmp_path: Path) -> None:
    vague = "".join(
        f"def load_{n}(path):\n    data = path\n    return data\n" for n in range(40)
    )
    found = mysterious_names(
        index_of(tmp_path, mod=vague + "def the_summary():\n    return 1\n").modules()
    )
    assert len(found) == MOST_NAMES
    assert "the_summary" in [c.symbol for c in found]
