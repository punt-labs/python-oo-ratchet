"""The repository's past as a total-count gate sees it: ``TallyHistory``."""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Set
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.domain.errors import GitError
from oo_ratchet.core.domain.ledgers import Ledger
from oo_ratchet.core.domain.tallies import Tally
from oo_ratchet.source_history import SourceHistory
from oo_ratchet.source_set import Source, SourceSelection
from oo_ratchet.sources import Sources

from .gitrepo import GitRepo
from .tallyformats import decode_ledger

if TYPE_CHECKING:
    from oo_ratchet.core.application.ports import ArchiveRepo

    from .statefiles import StateFile


class _SourceArchive[T]:
    """Export the base commit's portions, scan them, and key them by current paths."""

    _git: ArchiveRepo
    _scan: Callable[[Path | Sources, Path], T]
    _rebase: Callable[[T, str, str], T]

    def __new__(
        cls,
        git: ArchiveRepo,
        scan: Callable[[Path | Sources, Path], T],
        rebase: Callable[[T, str, str], T],
    ) -> Self:
        """Build an archive over ``git``.

        ``scan`` measures an exported tree; ``rebase`` renames the keys of its
        result from an old path to a new one.
        """
        self = super().__new__(cls)
        self._git, self._scan, self._rebase = git, scan, rebase
        return self

    def scan(self, ref: str, source: Sources) -> T | None:
        """Scan the namespace portions as they stood at ``ref``."""
        root = self._root(source)
        renames = self._renames(ref)
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            self._git.archive_paths(ref, self._paths(ref, source, renames, root), tree)
            target = SourceHistory.at(source, root, tree, renames)
            if isinstance(target, Path):
                return None
            report = self._scan(target, tree)
            for new, old in renames.items():
                report = self._rebase(report, old, new)
            return report

    def _root(self, source: Sources) -> Path:
        root = self._git.root
        if root is None:
            raise OSError("namespace rescanning requires a git repository")
        if not all(p.is_relative_to(root) for p in source.roots):
            raise OSError("namespace source is outside the git repository")
        return root

    @staticmethod
    def _output(git: ArchiveRepo, args: list[str], failure: str) -> str:
        output = git.run(args)
        if output is None:
            raise OSError(failure)
        return output

    def _renames(self, ref: str) -> dict[str, str]:
        output = self._output(
            self._git,
            ["diff", "--name-status", "-M", ref],
            f"git diff against {ref} failed",
        )
        renames: dict[str, str] = {}
        for line in output.splitlines():
            parts = line.split("\t")
            if parts[0].startswith("R") and len(parts) >= 3:
                renames[parts[2]] = parts[1]
        return renames

    def _paths(
        self, ref: str, source: Sources, renames: dict[str, str], root: Path
    ) -> list[str]:
        listing = self._output(
            self._git,
            ["ls-tree", "-r", "-t", "--name-only", "-z", ref],
            f"git ls-tree at {ref} failed",
        )
        tracked = listing.split("\0")
        patterns = SourceHistory.patterns(source, root, renames)
        selected = {p for p in [".", *tracked] if self._matches(p, patterns)}
        return sorted(selected | _toml_at(self._git, ref))

    @staticmethod
    def _matches(path: str, patterns: Set[str]) -> bool:
        return bool(path) and any(Path(path).full_match(p) for p in patterns)


def _toml_at(git: ArchiveRepo, ref: str) -> set[str]:
    """Return every TOML file of the commit ``ref``.

    The scan reads ruff configs anywhere in the repository, and the files they
    ``extend``, so the exported tree holds them all beside the source. A
    symlink is taken only when it is named like a config: the export refuses a
    link that leaves the tree, and no other link is read.
    """
    listing = git.run(["ls-tree", "-r", "-z", ref])
    if listing is None:
        raise GitError(f"git ls-tree at {ref} failed")
    found: set[str] = set()
    for entry in filter(None, listing.split("\0")):
        mode, kind, rest = entry.split(" ", 2)
        path = rest.partition("\t")[2]
        if kind != "blob" or not path.endswith(".toml"):
            continue
        if mode != "120000" or path.endswith(("pyproject.toml", "ruff.toml")):
            found.add(path)
    return found


class TallyRepo:
    """Count the source as it stood at a commit, with the gate's own scanner.

    The base side is a rescan of the commit's real source, materialized with
    ``git archive`` and scanned by the same function as the work tree, so the
    two counts cannot disagree about what counts. ``scan`` is the gate's
    scanner: it knows what a suppression is.
    """

    _git: GitRepo
    _target: Source
    _root: Path
    _scan: Callable[[Source, Path], Tally]
    _ledger_file: StateFile

    def __new__(
        cls,
        git: GitRepo,
        target: Source,
        root: Path,
        scan: Callable[[Source, Path], Tally],
        ledger_file: StateFile,
    ) -> Self:
        """Bind the repository state and the scan the gate compares against a base.

        ``git`` resolves and reads commits, ``scan`` measures ``target`` under
        ``root`` (the project root, also where the ledger path is rooted), and
        ``ledger_file`` names the ledger read at a commit.
        """
        self = super().__new__(cls)
        self._git = git
        self._target = target
        self._root = root
        self._scan = scan
        self._ledger_file = ledger_file
        return self

    def resolve(self, ref: str | None) -> str | None:
        """Return the comparison base: ``ref``, else the merge base of main."""
        return self._git.resolve(ref)

    def head(self) -> str | None:
        """Return the abbreviated HEAD commit."""
        return self._git.head()

    def adopted_at(self, ref: str) -> bool:
        """Return whether the scanned source tree exists at ``ref``."""
        return self._git.exists_at(ref, self._relpath(self._target))

    def ledger_at(self, ref: str) -> Ledger | None:
        """Return the ledger committed at ``ref``, ``None`` if absent.

        A malformed committed ledger fails closed, naming the in-tree path.
        """
        text = self._ledger_file.committed_at(self._git, ref)
        if text is None:
            return None
        return decode_ledger(text, str(self._ledger_file.path(self._root)))

    def tally_at(self, ref: str) -> Tally | None:
        """Return a fresh count of the target as it existed at ``ref``.

        ``None`` when the target did not exist at ``ref``.
        """
        archive = _SourceArchive(
            self._git,
            lambda target, root: self._scan(SourceSelection(target), root),
            lambda tally, old, new: tally.rebased(Tally.Reroot(old, new)),
        )
        return SourceSelection(self._target).select(
            lambda path: self._single(ref, path),
            lambda sources: archive.scan(ref, sources),
        )

    def _single(self, ref: str, target: Path) -> Tally | None:
        target_rel = self._relpath(target)
        if not self._git.exists_at(ref, target_rel):
            return None
        project_rel = self._relpath(self._root)
        # git rejects "" as a pathspec
        paths = [target_rel or ".", *sorted(_toml_at(self._git, ref))]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            self._git.archive_paths(ref, paths, tmp_root)
            project_root = tmp_root / project_rel if project_rel else tmp_root
            scan_target = tmp_root / target_rel
            scanned = self._scan(scan_target, project_root)
            # Rewire by_file keys from the temporary root onto ``target``
            # itself: both sides must key a file the same way.
            old, new = str(scan_target), str(target)
            if scan_target.is_dir():
                # Rebase whole segments; a "." target keys files as "pkg/a.py".
                old += "/"
                new = "" if new == "." else new.rstrip("/") + "/"
            return scanned.rebased(Tally.Reroot(old, new))

    def _relpath(self, path: Source) -> str:
        """Return ``path`` as a POSIX path relative to the repository root.

        Git pathspecs are root-relative. The root itself is ``""``, not ``"."``,
        which git rejects.
        """
        git_root = self._git.root
        if git_root is None:
            raise GitError("not inside a git repository")
        resolved = SourceSelection.path(path).resolve()
        try:
            rel = resolved.relative_to(git_root.resolve())
        except ValueError as exc:
            raise GitError(
                f"{resolved} is outside the git repository at {git_root}"
            ) from exc
        rel_str = rel.as_posix()
        return "" if rel_str == "." else rel_str
