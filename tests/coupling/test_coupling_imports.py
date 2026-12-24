"""Which of a package's own modules an import statement names."""

from __future__ import annotations

import ast

import pytest

from oo_ratchet.coupling.imports import ImportResolver
from oo_ratchet.coupling.packagemodules import PackageModules

_MODULES = frozenset({"logging", "types", "other", "sub", "sub.logging"})


def _imports(source: str, own: str = "other", *, flat: bool = False) -> set[str]:
    resolver = ImportResolver(own, PackageModules(_MODULES, "pkg", flat=flat))
    return resolver.internal_imports(ast.parse(source))


@pytest.mark.parametrize(
    "source",
    [
        "import logging\n",
        "import logging.handlers\n",
        "from logging import getLogger\n",
        "from types import SimpleNamespace\n",
        "import types as t\n",
    ],
)
def test_a_bare_name_is_python_s_module_not_the_package_s_own(source: str) -> None:
    """``import logging`` in a package is never the package's ``logging.py``."""
    assert _imports(source) == set()


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import pkg.logging\n", {"logging"}),
        ("from pkg import logging\n", {"logging"}),
        ("from . import logging\n", {"logging"}),
        ("from .logging import setup\n", {"logging"}),
        ("from pkg.sub import logging\n", {"sub", "sub.logging"}),
    ],
)
def test_the_package_s_own_module_is_named_through_the_package(
    source: str, expected: set[str]
) -> None:
    assert _imports(source) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from . import types\n", {"sub"}),
        ("from .types import SimpleNamespace\n", set[str]()),
    ],
)
def test_a_relative_name_is_not_a_root_module_of_the_same_name(
    source: str, expected: set[str]
) -> None:
    """In ``pkg/sub/user.py`` a ``.types`` is never ``pkg/types``.

    With no ``pkg/sub/types.py``, ``from . import types`` reads the name from
    ``pkg/sub/__init__.py``.
    """
    assert _imports(source, own="sub.user") == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from . import logging\n", {"sub.logging"}),
        ("from .logging import setup\n", {"sub.logging"}),
        ("from .. import types\n", {"types"}),
        ("from ..types import SimpleNamespace\n", {"types"}),
    ],
)
def test_a_relative_name_is_the_module_its_dots_reach(
    source: str, expected: set[str]
) -> None:
    assert _imports(source, own="sub.user") == expected


def test_a_flat_folder_s_bare_name_is_the_sibling_script() -> None:
    assert _imports("import logging\n", flat=True) == {"logging"}
