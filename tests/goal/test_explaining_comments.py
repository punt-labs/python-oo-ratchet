"""The Comments shortlist: which comments the advisor is asked to judge."""

from __future__ import annotations

from pathlib import Path

from oo_ratchet.core.domain.explaining_comments import (
    MOST_COMMENTS,
    explaining_comments,
)
from tests.goal.smell_support import index_of


def places(root: Path, source: str) -> list[tuple[str, int]]:
    """Return the symbol and line of each comment shortlisted in one module."""
    found = explaining_comments(index_of(root, mod=source).modules())
    return [(c.symbol, c.line) for c in found]


def test_a_block_of_three_lines_in_a_function_is_shortlisted(tmp_path: Path) -> None:
    found = places(
        tmp_path,
        """
        def load(path):
            # one
            # two
            # three
            return path
        """,
    )
    assert found == [("load", 3)]


def test_a_comment_over_five_lines_of_code_is_shortlisted(tmp_path: Path) -> None:
    found = places(
        tmp_path,
        """
        class Box:
            def fill(self, rows):
                # add them up
                a = 1
                b = 2
                c = 3
                d = 4
                return a + b + c + d
        """,
    )
    assert found == [("Box.fill", 4)]


def test_short_comments_and_those_outside_a_function_are_left(tmp_path: Path) -> None:
    found = places(
        tmp_path,
        """
        # one
        # two
        # three
        A = 1

        def load(path):
            # why: the caller owns the file
            a = 1
            b = 2

            c = 3
            d = 4
            text = "# not a comment"
            # noqa: E501
            # type: ignore
            # pragma: no cover
            return path  # trailing
        """,
    )
    assert found == []


def test_the_longest_come_first_and_the_list_is_capped(tmp_path: Path) -> None:
    many = "".join(
        f"def f{n}():\n    # a\n    # b\n    # c\n    return 1\n" for n in range(30)
    )
    long = "def big():\n" + "    # x\n" * 9 + "    return 1\n"
    found = explaining_comments(index_of(tmp_path, mod=many + long).modules())
    assert (len(found), found[0].symbol) == (MOST_COMMENTS, "big")
    assert "# x" in found[0].excerpt
