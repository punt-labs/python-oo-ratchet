"""ScannedFiles: a requested module reads exactly the files the scanner keyed by it."""

from __future__ import annotations

from oo_ratchet.core.adapters.scannedfiles import ScannedFiles
from tests.goal.scripted_model import MemoryFiles

FILES = {
    "src/app/kernel.py": "KERNEL",
    "src/app/internal/kernel.py": "INTERNAL_KERNEL",
    "src/app/__init__.py": "ROOT_INIT",
    "src/app/pkg/__init__.py": "PKG_INIT",
}
MODULES = {
    "kernel": ["src/app/kernel.py"],
    "internal.kernel": ["src/app/internal/kernel.py"],
    "__init__": ["src/app/__init__.py"],
    "pkg": ["src/app/pkg/__init__.py"],
}


def read(*paths: str) -> list[str]:
    """Return the paths ScannedFiles asked the inner reader for."""
    inner = MemoryFiles(FILES)
    ScannedFiles(inner, MODULES).read(paths, 1000)
    (asked, _) = inner.asked[0]
    return list(asked)


def test_a_module_reads_only_its_own_file() -> None:
    assert read("kernel.py", "kernel/__init__.py") == ["src/app/kernel.py"]


def test_a_nested_module_is_found_by_its_key() -> None:
    assert read("internal/kernel.py") == ["src/app/internal/kernel.py"]


def test_the_root_initializer_is_found() -> None:
    assert read("__init__.py", "__init__/__init__.py") == ["src/app/__init__.py"]


def test_a_package_is_found_by_its_initializer() -> None:
    assert read("pkg.py", "pkg/__init__.py") == ["src/app/pkg/__init__.py"]


def test_a_real_path_names_itself() -> None:
    assert read("src/app/kernel.py") == ["src/app/kernel.py"]


def test_an_unknown_module_reads_nothing() -> None:
    assert read("nothing.py") == []


def test_with_no_scanned_modules_nothing_can_be_read() -> None:
    """A scan that found no files names nothing; a model-chosen path is not followed."""
    inner = MemoryFiles(FILES)
    ScannedFiles(inner, {}).read(["src/app/kernel.py", "a/b.py"], 10)
    assert inner.asked == [((), 10)]
