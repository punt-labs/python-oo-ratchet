"""An interface with one implementation beside it, and the ones left alone."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from tests.design_runs import design_json

if TYPE_CHECKING:
    from pathlib import Path

RINGS = """[tool.oo-ratchet.layers]
entry = ["pkg", "pkg.entry"]
adapters = ["pkg.adapters", "pkg.adapters.*"]
application = ["pkg.application", "pkg.application.*"]
domain = ["pkg.domain", "pkg.domain.*"]
"""
ABC = (
    "from abc import ABC, abstractmethod\n\n"
    "class Store(ABC):\n"
    "    @abstractmethod\n"
    "    def load(self, key): ...\n\n"
)
PROTOCOL = (
    "from typing import Protocol\n\n"
    "class Store(Protocol):\n"
    "    def load(self, key): ...\n"
    "    def save(self, key, value): ...\n\n"
)
DISK = (
    "class DiskStore(Store):\n"
    "    def __init__(self, root): self._root = root\n"
    "    def load(self, key): return self._root / key\n"
    "    def save(self, key, value): self._root.write(key, value)\n\n"
)
MEMORY = DISK.replace("DiskStore", "MemoryStore")
USE = "def read(store: Store, key): return store.load(key)\n"
FOUND = {"Store": "only DiskStore implements it, in the same package: one class"}


def lone(tmp_path: Path, files: dict[str, str], rings: str = "") -> dict[str, str]:
    """Return the detail of each lone-implementation finding of ``files``, by symbol.

    ``files`` maps a path below the package ``pkg`` to its source; ``rings`` is
    the text of a ``pyproject.toml`` beside the package.
    """
    root = tmp_path / "pkg"
    for name, text in {"__init__.py": "", **files}.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        (target.parent / "__init__.py").touch()
        target.write_text(text)
    if rings:
        (tmp_path / "pyproject.toml").write_text(rings)
    rows: list[dict[str, object]] = json.loads(design_json(root))["findings"]
    found = [row for row in rows if row["rule"] == "lone-implementation"]
    return {str(row["symbol"]): str(row["detail"]) for row in found}


@pytest.mark.parametrize("interface", [ABC, PROTOCOL], ids=["abc", "protocol"])
def test_interface_with_one_implementation_beside_it_is_reported(
    tmp_path: Path, interface: str
) -> None:
    assert lone(tmp_path, {"store.py": interface + DISK + USE}) == FOUND


def test_implementation_in_another_module_of_the_package_is_reported(
    tmp_path: Path,
) -> None:
    files = {
        "ports.py": ABC,
        "disk.py": "from .ports import Store\n\n" + DISK + USE,
    }

    assert lone(tmp_path, files) == FOUND


def test_same_layer_and_package_is_reported_under_the_four_layers(
    tmp_path: Path,
) -> None:
    files = {"adapters/store.py": ABC + DISK + USE}

    assert lone(tmp_path, files, RINGS) == FOUND


def test_two_implementations_are_left_alone(tmp_path: Path) -> None:
    assert lone(tmp_path, {"store.py": ABC + DISK + MEMORY}) == {}


def test_interface_nothing_implements_is_left_alone(tmp_path: Path) -> None:
    assert lone(tmp_path, {"store.py": ABC + USE}) == {}


def test_two_classes_below_an_abstract_child_are_two_implementations(
    tmp_path: Path,
) -> None:
    child = "class Keyed(Store):\n    @abstractmethod\n    def key(self): ...\n\n"
    leaves = (DISK + MEMORY).replace("(Store)", "(Keyed)")

    assert lone(tmp_path, {"store.py": ABC + child + leaves}) == {}


def test_port_in_an_inner_layer_with_its_adapter_outside_is_left_alone(
    tmp_path: Path,
) -> None:
    files = {
        "domain/ports.py": ABC,
        "adapters/disk.py": "from pkg.domain.ports import Store\n\n" + DISK,
    }

    assert lone(tmp_path, files, RINGS) == {}


def test_implementation_in_another_package_is_left_alone(tmp_path: Path) -> None:
    files = {
        "ports/store.py": ABC,
        "disk/store.py": "from pkg.ports.store import Store\n\n" + DISK,
    }

    assert lone(tmp_path, files) == {}


def test_interface_another_package_names_is_left_alone(tmp_path: Path) -> None:
    files = {
        "stores/store.py": ABC + DISK,
        "reports/read.py": "from pkg.stores.store import Store\n\n" + USE,
    }

    assert lone(tmp_path, files) == {}


def test_interface_another_layer_names_is_left_alone(tmp_path: Path) -> None:
    files = {
        "adapters/store.py": ABC + DISK,
        "entry.py": "from pkg.adapters.store import Store\n\n" + USE,
    }

    assert lone(tmp_path, files, RINGS) == {}


@pytest.mark.parametrize(
    "offer",
    [
        {"stores/store.py": '__all__ = ["Store"]\n' + ABC + DISK},
        {
            "stores/store.py": ABC + DISK,
            "stores/__init__.py": "from .store import Store\n",
        },
    ],
    ids=["all", "package-init"],
)
def test_exported_interface_is_left_alone(
    tmp_path: Path, offer: dict[str, str]
) -> None:
    assert lone(tmp_path, offer) == {}


@pytest.mark.parametrize("fits", [DISK, DISK + MEMORY], ids=["one", "two"])
def test_protocol_no_class_names_as_a_base_is_left_alone(
    tmp_path: Path, fits: str
) -> None:
    files = {"store.py": PROTOCOL + fits.replace("(Store)", "") + USE}

    assert lone(tmp_path, files) == {}


def test_abstract_implementation_is_left_alone(tmp_path: Path) -> None:
    child = "class DiskStore(Store):\n    @abstractmethod\n    def key(self): ...\n\n"

    assert lone(tmp_path, {"store.py": ABC + child}) == {}


def test_interface_name_two_classes_share_is_left_alone(tmp_path: Path) -> None:
    files = {"store.py": ABC + DISK, "other.py": ABC}

    assert lone(tmp_path, files) == {}


def test_interface_its_own_module_uses_below_the_implementation_is_left_alone(
    tmp_path: Path,
) -> None:
    # console cannot name DiskStore: disk imports console.
    files = {
        "console.py": ABC + USE,
        "disk.py": "from .console import Store\n\n" + DISK,
    }

    assert lone(tmp_path, files) == {}


def test_interface_named_where_the_implementation_imports_is_left_alone(
    tmp_path: Path,
) -> None:
    files = {
        "ports.py": ABC,
        "shared.py": "from .ports import Store\n\n" + USE,
        "middle.py": "from . import shared\n",
        "disk.py": "from . import middle\nfrom .ports import Store\n\n" + DISK,
    }

    assert lone(tmp_path, files) == {}


def test_interface_named_above_the_implementation_is_reported(tmp_path: Path) -> None:
    files = {
        "ports.py": ABC,
        "disk.py": "from .ports import Store\n\n" + DISK,
        "use.py": "from .disk import DiskStore\nfrom .ports import Store\n\n" + USE,
    }

    assert lone(tmp_path, files) == FOUND


def test_interface_named_by_a_module_that_imports_its_implementation_is_reported(
    tmp_path: Path,
) -> None:
    # use and disk import each other already: naming DiskStore adds no import.
    files = {
        "disk.py": "from . import use\n" + ABC + DISK,
        "use.py": "from .disk import Store\n\n" + USE,
    }

    assert lone(tmp_path, files) == FOUND


def test_protocol_another_class_fits_without_naming_it_is_left_alone(
    tmp_path: Path,
) -> None:
    # read(MemoryStore()) type-checks only against the Protocol.
    files = {"store.py": PROTOCOL + DISK + MEMORY.replace("(Store)", "") + USE}

    assert lone(tmp_path, files) == {}


def test_abstract_class_another_class_resembles_is_still_reported(
    tmp_path: Path,
) -> None:
    files = {"store.py": ABC + DISK + MEMORY.replace("(Store)", "") + USE}

    assert lone(tmp_path, files) == FOUND


@pytest.mark.parametrize(
    "disk",
    [
        "import thirdparty\n\n" + DISK.replace("(Store)", "(thirdparty.Store)"),
        "from thirdparty import Store\n\n" + DISK,
    ],
)
def test_a_class_under_an_outside_base_of_the_same_name_is_no_implementation(
    tmp_path: Path, disk: str
) -> None:
    assert lone(tmp_path, {"ports.py": ABC + USE, "disk.py": disk}) == {}


def test_a_class_under_the_interface_with_a_type_argument_implements_it(
    tmp_path: Path,
) -> None:
    disk = "from .ports import Store\n\n" + DISK.replace("(Store)", "(Store[int])")
    assert lone(tmp_path, {"ports.py": ABC, "disk.py": disk + USE}) == FOUND
