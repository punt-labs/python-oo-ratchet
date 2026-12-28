"""The Mysterious Name shortlist: which names the advisor is asked to judge."""

from __future__ import annotations

from pathlib import Path

import pytest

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


def test_a_function_name_is_not_judged_for_having_no_verb(tmp_path: Path) -> None:
    found = symbols(
        tmp_path,
        """
        def the_summary():
            return 1

        class Box:
            def standings(self):
                return []
        """,
    )
    assert found == []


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


def test_the_list_is_capped_and_both_kinds_keep_a_place(tmp_path: Path) -> None:
    vague = "".join(
        f"def load_{n}(path):\n    data = path\n    return data\n" for n in range(40)
    )
    source = vague + "def read(fh):\n    return fh\n"
    found = mysterious_names(index_of(tmp_path, mod=source).modules())
    assert len(found) == MOST_NAMES
    assert "read.fh" in [c.symbol for c in found]


def test_a_form_feed_does_not_move_the_lines(tmp_path: Path) -> None:
    feeds = "\x0c\n" * 30
    source = f"def a(path):\n    return path\n{feeds}def load(path):\n    data = path\n"
    (found,) = mysterious_names(index_of(tmp_path, mod=source).modules())
    assert "    data = path" in found.excerpt


def test_a_vague_function_or_method_name_is_shortlisted(tmp_path: Path) -> None:
    source = """
    def do_it():
        return 1

    class Box:
        def stuff(self):
            self.data = 1
    """
    assert sorted(symbols(tmp_path, source)) == ["Box.stuff", "do_it"]


@pytest.mark.parametrize(
    "name",
    [*"efijknxyztEFXT", "fd", "id", "io", "ok", "db", "os", "re", "ws", "FD", "Id"],
)
def test_a_conventional_short_name_is_left_alone_wherever_it_is(
    tmp_path: Path, name: str
) -> None:
    source = f"def load({name}):\n    other_{name} = {name}\n    return {name}\n"
    assert symbols(tmp_path, source) == []


def test_a_type_variable_is_left_alone(tmp_path: Path) -> None:
    source = "from typing import TypeVar\nKT = TypeVar('KT')\nP = ParamSpec('P')\n"
    assert symbols(tmp_path, source) == []


@pytest.mark.parametrize("kind", ["TypeVar", "ParamSpec", "TypeVarTuple"])
def test_an_annotated_type_variable_is_left_alone(tmp_path: Path, kind: str) -> None:
    source = f"KT: {kind} = {kind}('KT')\nVT: {kind}\n"
    assert symbols(tmp_path, source) == ["VT"]


@pytest.mark.parametrize("name", ["q", "xs", "fh", "KV"])
def test_another_short_name_is_shortlisted(tmp_path: Path, name: str) -> None:
    source = f"def load({name}):\n    return {name}\n"
    assert symbols(tmp_path, source) == [f"load.{name}"]


def test_a_short_function_name_is_not_judged(tmp_path: Path) -> None:
    assert symbols(tmp_path, "def go():\n    return 1\n") == []


def test_a_lambda_parameter_is_left_alone(tmp_path: Path) -> None:
    source = """
    def load(rows):
        first = lambda o, data: o
        return sorted(rows, key=lambda qq: qq), first
    """
    assert symbols(tmp_path, source) == []


def test_an_unused_parameter_or_local_is_left_alone(tmp_path: Path) -> None:
    source = """
    def load(_s, *_a, **_kw):
        _q = _s
        try:
            return _q
        except OSError as _x:
            return None
    """
    assert symbols(tmp_path, source) == []


def test_a_private_module_or_class_name_is_still_judged(tmp_path: Path) -> None:
    source = """
    _s = 1

    class Box:
        _q = 2
    """
    assert sorted(symbols(tmp_path, source)) == ["Box._q", "_s"]
