"""Class and boundary rules that depend on a module's declared ring."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.core.domain.findings import Rules
from tests.design_runs import design_json

RINGS = """[tool.oo-ratchet.layers]
entry = ["pkg", "pkg.entry"]
adapters = ["pkg.adapters", "pkg.adapters.*"]
application = ["pkg.application"]
domain = ["pkg.domain", "pkg.domain.*"]
"""
DECLARED = """[tool.oo-ratchet.layers.kernel]
prefixes = ["domain", "adapters"]
imports = []

[tool.oo-ratchet.layers.edge]
prefixes = ["entry"]
imports = ["kernel"]
"""
STATELESS = "class Codec:\n    def decode(self, raw):\n        return raw\n"
BAG = (
    "class Codec:\n    def a(self):\n        return 1\n"
    "    def b(self):\n        return 2\n"
)
STORE = (
    "class Store:\n    def __init__(self):\n        self._d = {}\n"
    "    def get(self):\n        return self._d\n"
)
WIRE = "from .adapters.store import Store\n\n\ndef make():\n    return Store()\n"
BUILT = "\n\ndef codec():\n    return Codec()\n"
"""A use of ``Codec`` as a value: the boundary rings exempt only such a class."""


def tree(tmp_path: Path, files: dict[str, str], config: str | None) -> Path:
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "__init__.py").write_text("")
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        if target.parent != root:
            (target.parent / "__init__.py").touch()
    if config is not None:
        (tmp_path / "pyproject.toml").write_text(config)
    return root


def reported(root: Path, rule: str) -> set[str]:
    doc = json.loads(design_json(root))
    return {
        Path(r["path"]).relative_to(root).as_posix()
        for r in doc["findings"]
        if r["rule"] == rule
    }


@pytest.mark.parametrize("source", [STATELESS, BAG], ids=["single", "bag"])
@pytest.mark.parametrize("ring", ["adapters", "entry"])
def test_stateless_class_built_in_boundary_ring_is_not_reported(
    tmp_path: Path, source: str, ring: str
) -> None:
    module = "adapters/codec.py" if ring == "adapters" else "entry.py"
    rule = Rules.STATELESS_SINGLE if source == STATELESS else Rules.STATELESS_BAG
    assert reported(tree(tmp_path, {module: source + BUILT}, RINGS), rule) == set()


@pytest.mark.parametrize("module", ["domain/codec.py", "application.py"])
def test_stateless_class_in_inner_ring_is_still_reported(
    tmp_path: Path, module: str
) -> None:
    root = tree(tmp_path, {module: STATELESS}, RINGS)
    assert reported(root, Rules.STATELESS_SINGLE) == {module}


def test_stateless_class_without_rings_is_still_reported(tmp_path: Path) -> None:
    root = tree(tmp_path, {"adapters/codec.py": STATELESS}, None)
    assert reported(root, Rules.STATELESS_SINGLE) == {"adapters/codec.py"}


def test_stateless_class_with_declared_layers_is_still_reported(
    tmp_path: Path,
) -> None:
    root = tree(tmp_path, {"adapters/codec.py": STATELESS}, DECLARED)
    assert reported(root, Rules.STATELESS_SINGLE) == {"adapters/codec.py"}


def test_entry_may_import_a_concrete_adapter(tmp_path: Path) -> None:
    files = {"adapters/store.py": STORE, "entry.py": WIRE}
    assert reported(tree(tmp_path, files, RINGS), Rules.CONCRETE_IMPORT) == set()


def test_inner_ring_importing_a_concrete_class_is_still_reported(
    tmp_path: Path,
) -> None:
    files = {"adapters/store.py": STORE, "application.py": WIRE}
    root = tree(tmp_path, files, RINGS)
    assert reported(root, Rules.CONCRETE_IMPORT) == {"application.py"}


def test_concrete_import_without_rings_is_still_reported(tmp_path: Path) -> None:
    files = {"adapters/store.py": STORE, "entry.py": WIRE}
    root = tree(tmp_path, files, None)
    assert reported(root, Rules.CONCRETE_IMPORT) == {"entry.py"}


def test_unknown_ring_key_is_still_an_error(tmp_path: Path) -> None:
    root = tree(tmp_path, {}, RINGS + 'plugins = ["pkg.plugins"]\n')
    assert main(["design", "list", str(root)]) == 2


FROM_DOMAIN = "from ..domain.store import Store\n\n\ndef make():\n    return Store()\n"


def same_ring(ring: str) -> str:
    """Return RINGS with a second package, ``pkg.model``, in ``ring``."""
    line = next(ln for ln in RINGS.splitlines() if ln.startswith(ring + " = "))
    own = "" if f"pkg.{ring}.*" in line else f', "pkg.{ring}.*"'
    return RINGS.replace(line, line[:-1] + own + ', "pkg.model", "pkg.model.*"]')


@pytest.mark.parametrize(
    "importer,source",
    [
        ("application.py", FROM_DOMAIN.replace("..", ".")),
        ("adapters/wire.py", FROM_DOMAIN),
    ],
    ids=["application-to-domain", "adapters-to-domain"],
)
def test_import_of_a_concrete_inner_ring_class_is_not_reported(
    tmp_path: Path, importer: str, source: str
) -> None:
    files = {"domain/store.py": STORE, importer: source}
    assert reported(tree(tmp_path, files, RINGS), Rules.CONCRETE_IMPORT) == set()


def test_domain_to_domain_cross_package_concrete_import_is_not_reported(
    tmp_path: Path,
) -> None:
    files = {
        "model/store.py": STORE,
        "domain/wire.py": FROM_DOMAIN.replace("domain", "model"),
    }
    root = tree(tmp_path, files, same_ring("domain"))
    assert reported(root, Rules.CONCRETE_IMPORT) == set()


def test_adapters_to_adapters_cross_package_concrete_import_is_not_reported(
    tmp_path: Path,
) -> None:
    files = {
        "model/store.py": STORE,
        "adapters/wire.py": FROM_DOMAIN.replace("..domain", "..model"),
    }
    root = tree(tmp_path, files, same_ring("adapters"))
    assert reported(root, Rules.UNLAYERED_MODULE) == set()
    assert reported(root, Rules.CONCRETE_IMPORT) == set()


def test_application_to_application_concrete_import_is_reported(
    tmp_path: Path,
) -> None:
    files = {
        "model/store.py": STORE,
        "application/wire.py": FROM_DOMAIN.replace("..domain", "..model"),
    }
    root = tree(tmp_path, files, same_ring("application"))
    assert reported(root, Rules.UNLAYERED_MODULE) == set()
    assert reported(root, Rules.CONCRETE_IMPORT) == {"application/wire.py"}


def test_outward_concrete_import_is_reported(tmp_path: Path) -> None:
    files = {
        "adapters/store.py": STORE,
        "domain/wire.py": FROM_DOMAIN.replace("domain.store", "adapters.store"),
    }
    root = tree(tmp_path, files, RINGS)
    assert reported(root, Rules.CONCRETE_IMPORT) == {"domain/wire.py"}


def test_import_from_an_unlayered_module_is_reported(tmp_path: Path) -> None:
    files = {
        "loose/store.py": STORE,
        "application.py": "from .loose.store import Store\n",
    }
    root = tree(tmp_path, files, RINGS)
    assert reported(root, Rules.CONCRETE_IMPORT) == {"application.py"}


def test_inward_concrete_import_without_rings_is_still_reported(
    tmp_path: Path,
) -> None:
    files = {
        "domain/store.py": STORE,
        "application.py": "from .domain.store import Store\n",
    }
    root = tree(tmp_path, files, None)
    assert reported(root, Rules.CONCRETE_IMPORT) == {"application.py"}
