"""Which category each suppression comment counts in, by where it stands."""

from __future__ import annotations

import pytest

from oo_ratchet.suppression.patterns import FileSuppressions

_NOQA = "# no" + "qa"
_IGNORE = "# type: " + "ignore"
_PYLINT = "# pylint: " + "disable=all"
_RUFF = "# ruff: no" + "qa"


@pytest.mark.parametrize(
    ("source", "counts"),
    [
        (f"{_IGNORE}\nx = 1\n", {"file_level": 1}),
        (f"x = 1\n{_IGNORE}\ny = 2\n", {}),
        (f"{_IGNORE}\n", {"file_level": 1}),
        (f"{_PYLINT}\nx = 1\n", {"file_level": 1}),
        (f"x = 1\n{_PYLINT}\n", {"file_level": 1}),
        (f"x = 1  {_PYLINT}\n", {"pylint_disable": 1}),
        (f"x = 1\n{_RUFF}\n", {"file_level": 1}),
        (f"x = 1  {_RUFF}\n", {"file_level": 1}),
        (f"x = 1  {_IGNORE}  {_NOQA}\n", {"noqa": 1, "type_ignore": 1}),
        (f"x = 1\n{_NOQA}\n", {}),
        (f"x = '''\n  {_NOQA}\n", {"noqa": 1}),
    ],
)
def test_category(source: str, counts: dict[str, int]) -> None:
    assert FileSuppressions("m.py", source).to_dict() == counts
