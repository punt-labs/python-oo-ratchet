"""Follow each file back through a branched history, renames included."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping


class Change(NamedTuple):
    """One file a commit changed against a parent: git's status and names."""

    status: str
    old: str
    new: str


@dataclass(frozen=True, slots=True)
class Commit:
    """One commit, with what it changed against each of its parents.

    A commit without a parent holds its changes under the empty name.
    """

    sha: str
    parents: tuple[str, ...]
    changes: Mapping[str, tuple[Change, ...]]

    @property
    def is_merge(self) -> bool:
        """Return whether the commit joins two or more histories."""
        return len(self.parents) > 1

    def changed(self) -> Iterator[str]:
        """Return the name, after the commit, of each file in any of its diffs."""
        return (change.new for diff in self.changes.values() for change in diff)

    def against(self, parent: str) -> tuple[Change, ...]:
        """Return what the commit changed against ``parent``."""
        return self.changes.get(parent, ())


# What each name in one commit is called today; None for a name whose file
# today is another one. A name that is not held is called the same.
type _Names = dict[str, str | None]


@dataclass(slots=True)
class NameTrail:
    """The names each commit still to be read gets from its children.

    ``uncertain`` collects today's names of the files whose children give
    different accounts of one commit.
    """

    held: dict[str, _Names] = field(default_factory=dict[str, _Names])
    uncertain: set[str] = field(default_factory=set[str])

    def walk(self, commits: Iterable[Commit]) -> Iterator[tuple[str, frozenset[str]]]:
        """Yield each commit that is no merge, with today's names it touched.

        ``commits`` come children before parents.
        """
        for commit in commits:
            names = self.held.pop(commit.sha, {})
            if not commit.is_merge:
                touched = (names.get(new, new) for new in commit.changed())
                yield commit.sha, frozenset(filter(None, touched))
            for parent in commit.parents:
                self._hand(parent, _before(names, commit.against(parent)))

    def _hand(self, parent: str, names: _Names) -> None:
        held = self.held.setdefault(parent, names)
        if held is not names:
            for name in held.keys() | names.keys():
                accounts = {held.get(name, name), names.get(name, name)}
                if len(accounts) > 1:
                    self.uncertain.update(filter(None, accounts))


def _before(names: _Names, changes: tuple[Change, ...]) -> _Names:
    """Return the names as they were before ``changes``.

    ``names`` itself when nothing was added or renamed, so that commits share
    one table until a change parts them.
    """
    moved = [change for change in changes if change.status in "ACR"]
    if not moved:
        return names
    renamed = {c.old: names.get(c.new, c.new) for c in moved if c.status == "R"}
    return names | dict.fromkeys(c.new for c in moved) | renamed
