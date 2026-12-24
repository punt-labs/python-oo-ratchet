"""A bare ``import name`` is a sibling in a flat folder, Python's in a package."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main as oo_ratchet_main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

type Scores = dict[str, tuple[int, int]]


@pytest.fixture
def show(
    git_sandbox: GitSandbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Show:
    monkeypatch.chdir(git_sandbox.root)
    return Show(git_sandbox, capsys)


class Show:
    """Write files and run ``coupling show`` over them."""

    _sandbox: GitSandbox
    _capsys: pytest.CaptureFixture[str]

    def __new__(cls, sandbox: GitSandbox, capsys: pytest.CaptureFixture[str]) -> Show:
        self = super().__new__(cls)
        self._sandbox = sandbox
        self._capsys = capsys
        return self

    def run(self, files: dict[str, str], *args: str) -> tuple[int, Scores]:
        """Return the exit code and each file's (imports, in a circle)."""
        for path, text in files.items():
            self._sandbox.write(path, text)
        self._capsys.readouterr()
        code = oo_ratchet_main(["--json", "coupling", "show", *args])
        rows = json.loads(self._capsys.readouterr().out)["per_file"]
        scores = {
            row["file"]: (row["efferent_coupling"], row["circular_imports"])
            for row in rows
        }
        return code, scores


def test_a_flat_folder_s_bare_import_is_the_sibling(show: Show) -> None:
    """No ``__init__.py`` and no namespace: ``import b`` loads ``b.py``."""
    files = {"scripts/a.py": "import b\n", "scripts/b.py": "import a\n"}
    code, scores = show.run(files, "scripts")
    assert scores == {"scripts/a.py": (1, 1), "scripts/b.py": (1, 1)}
    assert code == 1


def test_a_flat_folder_s_eleven_bare_imports_are_over_the_limit(show: Show) -> None:
    names = [f"m{n:02d}" for n in range(11)]
    files = {f"tools/{name}.py": "x = 1\n" for name in names}
    files["tools/hub.py"] = "".join(f"import {name}\n" for name in names)
    code, scores = show.run(files, "tools")
    assert scores["tools/hub.py"] == (11, 0)
    assert code == 1


def test_a_package_s_bare_import_is_python_s_module(show: Show) -> None:
    """``import logging`` in a package is not the package's ``logging.py``."""
    files = {
        "pkg/__init__.py": "",
        "pkg/logging.py": "import pkg.user\n",
        "pkg/user.py": "import logging\n",
    }
    code, scores = show.run(files, "pkg")
    assert scores["pkg/user.py"] == (0, 0)
    assert scores["pkg/logging.py"] == (1, 0)
    assert code == 0


def test_a_namespace_s_bare_import_is_python_s_module(show: Show) -> None:
    """A declared namespace has no ``__init__.py`` and is still a package."""
    files = {"src/ns/pty.py": "x = 1\n", "src/ns/user.py": "import pty\n"}
    code, scores = show.run(files, "--namespace", "ns", "src/ns")
    assert scores["src/ns/user.py"] == (0, 0)
    assert code == 0


def test_a_flat_folder_s_import_reaches_into_its_subfolders(show: Show) -> None:
    """``import sub.c`` next to a script loads ``sub/c.py``.

    The subfolder may have an ``__init__.py`` or not. ``from reg import f``
    loads both ``reg/__init__.py`` and ``reg/f.py``, so ``a.py`` imports five.
    """
    lines = ["import sub.c", "from sub import d", "import reg.e", "from reg import f"]
    files = {
        "flat/a.py": "\n".join(lines) + "\n",
        "flat/sub/c.py": "import a\n",
        "flat/sub/d.py": "import a\n",
        "flat/reg/__init__.py": "",
        "flat/reg/e.py": "import a\n",
        "flat/reg/f.py": "import a\n",
    }
    code, scores = show.run(files, "flat")
    assert scores["flat/a.py"] == (5, 1)
    assert scores["flat/sub/c.py"] == (1, 1)
    assert scores["flat/reg/e.py"] == (1, 1)
    assert code == 1


def test_an_import_runs_the_initializers_above_the_module(show: Show) -> None:
    """``import pkg.sub.c`` runs ``pkg/sub/__init__.py``, which imports back.

    The initializer joins the circle check and not the import count.
    """
    files = {
        "pkg/__init__.py": "",
        "pkg/a.py": "import pkg.sub.c\n",
        "pkg/sub/__init__.py": "import pkg.a\n",
        "pkg/sub/c.py": "x = 1\n",
    }
    code, scores = show.run(files, "pkg")
    assert scores["pkg/a.py"] == (1, 1)
    assert scores["pkg/sub/__init__.py"] == (1, 1)
    assert scores["pkg/sub/c.py"] == (0, 0)
    assert code == 1


def test_a_module_s_own_packages_are_not_imported_again(show: Show) -> None:
    """An initializer that re-exports its modules makes no circle.

    Python has already started ``pkg/sub/__init__.py`` when ``c.py`` runs.
    """
    files = {
        "pkg/__init__.py": "",
        "pkg/a.py": "import pkg.sub.c\n",
        "pkg/sub/__init__.py": "from .c import x\n",
        "pkg/sub/c.py": "from .d import x\n",
        "pkg/sub/d.py": "x = 1\n",
    }
    code, scores = show.run(files, "pkg")
    assert {score[1] for score in scores.values()} == {0}
    assert code == 0


def test_a_name_from_the_module_s_own_package_reads_its_initializer(
    show: Show,
) -> None:
    """``from . import Y`` reads ``Y`` from ``pkg/sub/__init__.py``.

    Python fails here: the initializer imports ``c`` before it defines ``Y``.
    """
    files = {
        "pkg/__init__.py": "",
        "pkg/sub/__init__.py": "from .c import x\nY = 1\n",
        "pkg/sub/c.py": "from . import Y\nx = 1\n",
    }
    code, scores = show.run(files, "pkg")
    assert scores["pkg/sub/c.py"] == (1, 1)
    assert scores["pkg/sub/__init__.py"] == (1, 1)
    assert code == 1


def test_a_relative_import_of_a_module_by_name_imports_the_module(show: Show) -> None:
    """``from ..other import d`` imports ``other/d.py``, not only ``other``."""
    files = {
        "pkg/__init__.py": "",
        "pkg/other/__init__.py": "",
        "pkg/other/d.py": "import pkg.sub.c\n",
        "pkg/sub/__init__.py": "from ..other import d\n",
        "pkg/sub/c.py": "x = 1\n",
    }
    code, scores = show.run(files, "pkg")
    assert scores["pkg/sub/__init__.py"] == (2, 1)
    assert scores["pkg/other/d.py"] == (1, 1)
    assert code == 1


def test_a_name_from_the_root_package_reads_the_root_initializer(show: Show) -> None:
    """``from pkg import LATE`` and ``from .. import LATE`` read ``pkg/__init__.py``.

    Python fails here: the root initializer imports ``a`` before ``LATE``.
    """
    files = {
        "pkg/__init__.py": "from pkg.a import f\nLATE = 1\n",
        "pkg/a.py": "import pkg.sub.c\n\n\ndef f() -> None: ...\n",
        "pkg/sub/__init__.py": "",
        "pkg/sub/c.py": "from pkg import LATE\n",
        "pkg/sub/e.py": "from .. import LATE\n",
    }
    code, scores = show.run(files, "pkg")
    assert scores["pkg/sub/c.py"] == (1, 1)
    assert scores["pkg/a.py"] == (1, 1)
    assert scores["pkg/__init__.py"] == (1, 1)
    assert scores["pkg/sub/e.py"] == (1, 0)
    assert code == 1
