"""``module_size`` counts code lines only: no blanks, comments or docstrings."""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.core.domain.code_lines import code_lines, definition_code_lines
from oo_ratchet.oo.metrics import module_metrics


def _scores(source: str) -> dict[str, float | int]:
    """Parse ``source`` and score it, as the scorer does for a file."""
    return module_metrics(source, ast.parse(source))


def _count(source: str) -> int:
    return code_lines(source, ast.parse(source))


@pytest.mark.parametrize("mark", ["\f", "\x1c", "\x85", "\u2028"])
def test_lines_are_numbered_as_the_parser_numbers_them(mark: str) -> None:
    # str.splitlines ends a line at each of these; the parser does not.
    # A blank line after the character is where the old numbering went wrong.
    source = f'# a{mark}b\n\nX = "{mark}"\n\ndef f():\n    """Doc."""\n    return 1\n'
    assert _count(source) == 3


def test_a_form_feed_line_does_not_shift_the_count() -> None:
    assert _count("x = 1\n\f\ny = 2\n\nz = 3\n") == 3


def test_carriage_returns_end_a_line_as_they_do_for_the_parser() -> None:
    assert _count("x = 1\r\n# note\r\ny = 2\rz = 3\n") == 3


def test_a_class_is_counted_inside_its_module() -> None:
    source = (
        "import os\n\f\n"
        "class A:\n"
        '    """Doc."""\n\n'
        "    @staticmethod\n"
        "    def f() -> int:\n"
        "        # why\n"
        "        return 1\n"
        "x = 1\n"
    )
    tree = ast.parse(source)
    (node,) = (n for n in tree.body if isinstance(n, ast.ClassDef))
    assert definition_code_lines(source, tree, node) == 4


class TestCodeLines:
    def test_comments_and_blank_lines_do_not_count(self) -> None:
        assert _count("# header\n\nx = 1  # trailing\n\n# y = 2\n") == 1

    def test_module_class_and_function_docstrings_do_not_count(self) -> None:
        source = (
            '"""Module.\n\nMore.\n"""\n'
            "class A:\n"
            '    """Class."""\n'
            "    def f(self) -> int:\n"
            "        '''Multi\n        line.\n        '''\n"
            "        return 1\n"
            "async def g() -> None:\n"
            '    """Async."""\n'
        )
        assert _count(source) == 4

    def test_implicitly_concatenated_docstring_does_not_count(self) -> None:
        assert _count('def f() -> None:\n    "a" \\\n    "b"\n    x = 1\n') == 2

    def test_non_docstring_strings_count(self) -> None:
        source = (
            "def f() -> str:\n"
            "    x = 1\n"
            '    """not a docstring"""\n'
            '    return """a\n\nb"""\n'
        )
        assert _count(source) == 5

    def test_docstring_sharing_a_line_with_code_counts_once(self) -> None:
        assert _count('def f() -> None: "doc"\n') == 1
        assert _count('"""doc"""; x = 1\n') == 1

    def test_module_size_uses_code_lines(self) -> None:
        source = '"""Doc."""\n\n# c\nx = 1\n'
        assert _scores(source)["module_size"] == 1

    def test_docstring_after_non_ascii_name_does_not_count(self) -> None:
        source = "class Café: '''multi\n    line\n    '''\nx = 1\n"
        assert _count(source) == 2
