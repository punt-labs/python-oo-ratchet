"""Which commits changed each file, and how often files changed together."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path


@dataclass(frozen=True, slots=True)
class Tally:
    """Of the commits that touched any of some files, how many touched all."""

    together: int
    either: int

    @property
    def share(self) -> float:
        """Return the share of those commits that touched every file."""
        return self.together / self.either if self.either else 0.0

    def __str__(self) -> str:
        return f"changed together in {self.together} of {self.either} commits"


def _no_commits() -> dict[Path, frozenset[str]]:
    return {}


@dataclass(frozen=True, slots=True)
class CoChanges:
    """The commits that touched each file. Empty when history is no evidence."""

    commits: Mapping[Path, frozenset[str]] = field(default_factory=_no_commits)

    @classmethod
    def with_tests(
        cls, commits: Mapping[Path, frozenset[str]], uncertain: Iterable[Path] = ()
    ) -> CoChanges:
        """Return the history with each module and its own tests as one file.

        A test's commits are its module's. A file in ``uncertain`` is left
        out, and with it the module or tests it is one file with.
        """
        paths = {*commits, *uncertain}
        modules = {(p.parent, p.stem.lstrip("_")): p for p in paths if not _subject(p)}
        one = {p: _module_of(p, modules) for p in paths}
        unknown = {one[p] for p in uncertain}
        held: dict[Path, frozenset[str]] = {}
        for path, found in commits.items():
            if one[path] not in unknown:
                held[one[path]] = held.get(one[path], frozenset[str]()) | found
        return cls(held)

    def of(self, path: Path) -> frozenset[str]:
        """Return the commits that touched ``path``."""
        return self.commits.get(path, frozenset[str]())

    def between(self, first: Path, second: Path) -> Tally | None:
        """Return the tally of two files, None unless history holds both."""
        if not (self.of(first) and self.of(second)):
            return None
        return self.tally((first, second))

    def tally(self, paths: Iterable[Path]) -> Tally:
        """Return how many commits touched all of ``paths``, and how many any."""
        held = [self.of(path) for path in paths]
        if not held:
            return Tally(0, 0)
        first, *rest = held
        return Tally(len(first.intersection(*rest)), len(first.union(*rest)))


def is_test(name: str) -> bool:
    """Return whether the repository-relative ``name`` is a test's file."""
    *folders, file = name.split("/")
    stem = file.removesuffix(".py")
    named = stem.startswith("test_") or stem.endswith("_test")
    return named or stem == "conftest" or "tests" in folders


def _subject(path: Path) -> str:
    """Return the module name a test file is named for, empty for any other."""
    stem = path.stem
    subject = stem.removeprefix("test_").removesuffix("_test")
    return subject if subject != stem else ""


def _module_of(path: Path, modules: Mapping[tuple[Path, str], Path]) -> Path:
    """Return the module ``path`` tests, else ``path`` itself.

    A module's own tests are beside it or in a ``tests`` folder beside it.
    """
    subject = _subject(path)
    if not subject:
        return path
    folders = [path.parent]
    if path.parent.name == "tests":
        folders.append(path.parent.parent)
    found = (modules.get((folder, subject)) for folder in folders)
    return next((module for module in found if module is not None), path)
