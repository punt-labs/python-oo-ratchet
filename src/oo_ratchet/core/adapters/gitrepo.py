"""The one git adapter: implements ``History`` for every gate."""

from __future__ import annotations

import io
import logging
import os
import stat
import subprocess
import tarfile
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.application.bases import Bases
from oo_ratchet.core.domain.changes import Diff
from oo_ratchet.core.domain.errors import (
    BoundaryError,
    GitError,
    IncompleteScanError,
    StateError,
)
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import Rows

from . import checkoutroot
from .formats import AuditFormat, decode_baseline
from .gitprocess import run_bytes, run_text

if TYPE_CHECKING:
    from .statefiles import StateFile

logger = logging.getLogger(__name__)

TIMEOUT = 10
# A scratch checkout is the commit, whole: none of the caller's sparse patterns,
# and a version 2 index of its own, which no reader has to ask git about. Under
# a hook, the environment would answer such a question from the caller's index.
_WHOLE_TREE = (
    "-c",
    "core.sparseCheckout=false",
    "-c",
    "core.splitIndex=false",
    "-c",
    "index.sparse=false",
    "-c",
    "index.version=2",
)
# The one setting of the environment that outranks those.
_INDEX_FORMAT = frozenset({"GIT_INDEX_VERSION"})


def _required(state: StateFile | None) -> StateFile:
    """Return ``state``; a handle built without state files cannot answer."""
    if state is None:
        msg = "this repository handle was built without state files"
        raise GitError(msg)
    return state


class GitRepo:
    """Answer the gates' git questions, degrading to ``None`` outside a repo.

    A real git error raises ``GitError`` rather than reading as absence, so a
    gate never fails open on a broken git call.
    """

    _start: Path
    _root: Path | None
    _baseline_file: StateFile | None
    _audit_file: StateFile | None

    def __new__(
        cls,
        start: Path,
        baseline_file: StateFile | None,
        audit_file: StateFile | None,
    ) -> Self:
        """Find the repository holding ``start``; its root is ``None`` outside one.

        ``baseline_file`` and ``audit_file`` name the state files read at a
        commit; ``None`` for a gate that commits none.

        Raises:
            IncompleteScanError: Git refuses the repository for a reason other
                than "not a repository" (dubious ownership, a broken ``.git``).
        """
        self = super().__new__(cls)
        self._start = start
        self._root = cls._toplevel(start)
        self._baseline_file = baseline_file
        self._audit_file = audit_file
        return self

    @classmethod
    def _toplevel(cls, start: Path) -> Path | None:
        """Return the work tree containing ``start``; ``None`` outside any repo.

        Only git's "not a git repository (or any parent ...)" answer is
        absence. Any other refusal (dubious ownership, an unsupported
        repository format, a broken ``.git``) raises ``IncompleteScanError``:
        read as absence, it would send the gate to the cwd for its config.
        """
        mode = _mode(start)
        if mode is None:
            return None  # nothing on disk to belong to a repository
        # A file source is looked up from its directory.
        where = _asked_from(start if stat.S_ISDIR(mode) else start.parent)
        return _work_tree(start, where, frozenset())

    @classmethod
    def stateless(cls, start: Path) -> Self:
        """Return a repository handle for a gate that commits no state files.

        ``baseline_at``, ``audit_at`` and ``adopted_at`` are meaningless on it.
        """
        return cls(start, None, None)

    @property
    def root(self) -> Path | None:
        """Return the repository root, or ``None`` outside a repo."""
        return self._root

    def project_root(self) -> Path:
        """Return the suppressions gate's root: the repository root, else the cwd."""
        return self._root or Path.cwd()

    def run(self, args: list[str], timeout: float = TIMEOUT) -> str | None:
        """Run one git command in the repository: stdout, or ``None`` on failure."""
        if self._root is None:
            return None
        return self._run(
            ["git", "-c", "core.quotePath=false", *args], self._root, timeout
        )

    def worktree(
        self, args: list[str], timeout: float = TIMEOUT
    ) -> subprocess.CompletedProcess[str]:
        """Run ``git worktree`` apart from the caller's index and work tree.

        The repository stays the one the environment names (``GIT_DIR``).
        The caller reads the return code; git's own words are in ``stderr``.
        """
        if self._root is None:
            raise GitError("not inside a git repository")
        command = ["git", "-c", "core.quotePath=false", *_WHOLE_TREE, "worktree", *args]
        apart = checkoutroot.CHECKOUT_BOUND | _INDEX_FORMAT
        return self._call(command, self._root, timeout, apart)

    @staticmethod
    def _refuse_named(ref: str | None, start: Path) -> None:
        """Raise ``GitError`` for a ref named outside any repository."""
        if ref is not None:
            msg = (
                f"--base-ref {Bases.shown(ref)} needs a git repository; "
                f"{Bases.shown(str(start))} is not inside one"
            )
            raise GitError(msg)

    def resolve(self, ref: str | None) -> str | None:
        """Return the comparison base: ``ref`` as a commit, else the merge base.

        ``None`` means only that the ref does not exist (or, for the merge
        base, that origin/main and HEAD share no history). A ref git cannot
        read, or a merge base it cannot compute, raises ``IncompleteScanError``:
        read as "unresolved" it would bootstrap-pass a first adoption.

        Raises:
            GitError: ``ref`` is named outside any repository, where no commit
                can exist: read as "unresolved" it would blame the ref, or
                bootstrap-pass a first adoption.
        """
        if self._root is None:
            self._refuse_named(ref, self._start)
            return None
        if ref is not None:
            return self._commit(ref)
        if self._named("origin/main") is None:
            return None
        found = self._answer(["merge-base", "origin/main", "HEAD"])
        if found.returncode == 1 and not found.stderr.strip():
            return None
        return self._stdout(found, "compute the merge base of origin/main and HEAD")

    def _commit(self, ref: str) -> str | None:
        """Peel ``ref`` to a commit; a name whose object is missing raises.

        A literal object id git does not have is a ref that does not exist
        here (a shallow clone, a typo), so it is unresolved. A branch or tag
        that points at a missing object is a damaged repository.
        """
        target = self._named(ref)
        if target is None:
            return None
        found = self._answer(["rev-parse", "--verify", f"{ref}^{{commit}}"])
        if found.returncode != 0 and target == ref.lower():
            return None
        return self._stdout(found, f"read the commit {ref}")

    def _named(self, ref: str) -> str | None:
        """Return the object id ``ref`` names, ``None`` if it names nothing."""
        found = self._answer(["rev-parse", "--verify", "--quiet", ref])
        if found.returncode == 1 and not found.stderr.strip():
            return None
        return self._stdout(found, f"look up {ref}")

    def _answer(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        root = self._root
        if root is None:
            raise GitError("not inside a git repository")
        return self._call(["git", "-c", "core.quotePath=false", *args], root)

    @classmethod
    def _stdout(cls, found: subprocess.CompletedProcess[str], what: str) -> str:
        if found.returncode != 0:
            detail = _detail(found.returncode, found.stderr)
            raise IncompleteScanError(f"git cannot {what}: {detail}")
        return found.stdout.strip()

    def head(self) -> str | None:
        """Return the abbreviated HEAD commit."""
        out = self.run(["rev-parse", "--short", "HEAD"])
        return out.strip() if out is not None else None

    def binding_commits(self, base: str) -> tuple[str, ...]:
        """Return ``base``, the tip of origin/main and each commit being merged.

        The tip covers ``git merge --squash``, which leaves no ``MERGE_HEAD``.
        """
        if self._root is None:
            raise GitError("not inside a git repository")
        found = (base, self._named("origin/main"), *_merge_heads(self._root))
        return tuple(dict.fromkeys(commit for commit in found if commit))

    def changes_since(self, base: str) -> Diff:
        """Return the files changed from ``base`` to the work tree, with renames."""
        out = self.run(["diff", "--name-status", "-M", base])
        if out is None:
            raise GitError(f"git diff against {base} failed")
        return Diff.from_name_status(out)

    def baseline_at(self, ref: str) -> Rows | None:
        """Return the baseline committed at ``ref``, ``None`` if it is absent."""
        state = _required(self._baseline_file)
        if self._root is None:
            return None
        text = state.committed_at(self, ref)
        if text is None:
            return None
        return decode_baseline(text, f"{ref}:{state.relative}")

    def adopted_at(self, ref: str) -> bool:
        """Return whether a baseline file is committed at ``ref``."""
        state = _required(self._baseline_file)
        return self._root is not None and state.committed_at(self, ref) is not None

    def audit_at(self, ref: str) -> tuple[AuditRecord, ...] | None:
        """Return the audit records committed at ``ref``, ``None`` if absent."""
        state = _required(self._audit_file)
        if self._root is None:
            return None
        text = state.committed_at(self, ref)
        try:
            return None if text is None else AuditFormat.decode(text)
        except StateError as exc:
            msg = f"audit log at {ref}: {exc}"
            raise StateError(msg) from exc

    def exists_at(self, ref: str, path: str) -> bool:
        """Return whether ``path`` is a blob or tree at ``ref``.

        ``git cat-file -e`` exits 128 both for "not in this tree" and for
        unrelated failures (a corrupt object, a bad ref spelling); only the
        former is absence. A blank ``path`` addresses the root tree.
        """
        root = self._root
        if root is None:
            raise GitError("not inside a git repository")
        spec = f"{ref}:{path}"
        result = self._call(["git", "cat-file", "-e", spec], root)
        if result.returncode == 0:
            return True
        if self._absent(result.returncode, result.stderr):
            return False
        detail = _detail(result.returncode, result.stderr.lower())
        raise GitError(f"git cat-file -e {spec} errored: {detail}")

    def archive_paths(self, ref: str, paths: Sequence[str], dest: Path) -> None:
        """Materialize ``paths`` as they existed at ``ref`` into ``dest``.

        One ``git archive``, extracted in-process. Callers pass only paths
        present at ``ref`` (``exists_at``): ``git archive`` errors on a
        pathspec that matches nothing.
        """
        root = self._root
        if root is None:
            raise GitError("not inside a git repository")
        if not paths:
            return
        archive = git_output(root, ["archive", ref, "--", *paths])
        try:
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                # The "data" filter (PEP 706) refuses links, devices and any
                # member that escapes ``dest``.
                tar.extractall(dest, filter="data")
        except (tarfile.TarError, OSError) as exc:
            raise GitError(f"tar extraction of {ref} archive failed: {exc}") from exc

    @classmethod
    def _run(cls, args: list[str], cwd: Path, timeout: float = TIMEOUT) -> str | None:
        result = cls._call(args, cwd, timeout)
        return result.stdout if result.returncode == 0 else None

    @staticmethod
    def _call(
        args: list[str],
        cwd: Path,
        timeout: float = TIMEOUT,
        without: frozenset[str] = frozenset(),
    ) -> subprocess.CompletedProcess[str]:
        """Run git in the C locale, as ``_call_git`` does."""
        return _call_git(args, cwd, timeout, without)

    def show(self, ref: str, path: str) -> str | None:
        """Return ``git show ref:path``, ``None`` only when the path is absent.

        git runs in the C locale (``_call``): ``_absent`` reads its English
        "does not exist" answer.
        """
        if self._root is None:
            return None
        try:
            result = self._call(["git", "show", f"{ref}:{path}"], self._root)
        except GitError as exc:  # the decode error names neither
            raise GitError(f"{ref}:{path}: {exc}") from exc
        if result.returncode == 0:
            return result.stdout
        if self._absent(result.returncode, result.stderr):
            return None
        detail = _detail(result.returncode, result.stderr)
        raise GitError(f"git show {ref}:{path} errored: {detail}")

    @staticmethod
    def _absent(returncode: int, stderr: str) -> bool:
        lowered = stderr.lower()
        return returncode == 128 and (
            "does not exist in" in lowered or "exists on disk, but not in" in lowered
        )


def git_output(root: Path, args: list[str], timeout: float = TIMEOUT) -> bytes:
    """Run one git command that must succeed, and return its exact bytes.

    Raises:
        GitError: git does not run, or it fails.
    """
    what = f"git {' '.join(args[:2])}"
    try:
        done = run_bytes(["git", *args], cwd=root, timeout=timeout, env=_c_locale())
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        raise GitError(f"{what} failed to run: {exc}") from exc
    if done.returncode != 0:
        detail = done.stderr.decode(errors="replace").strip()
        raise GitError(f"{what} errored: {detail or f'exit {done.returncode}'}")
    return done.stdout


def _detail(returncode: int, stderr: str) -> str:
    return stderr.strip() or f"exit {returncode}"


def _merge_heads(root: Path) -> tuple[str, ...]:
    """Return each commit in ``MERGE_HEAD``; an octopus merge has several.

    ``rev-parse MERGE_HEAD`` answers only the first, so the file is read.
    """
    where = git_output(root, ["rev-parse", "--git-path", "MERGE_HEAD"])
    try:
        return tuple((root / os.fsdecode(where).strip()).read_text().split())
    except FileNotFoundError:
        return ()
    except (OSError, UnicodeDecodeError) as exc:
        raise GitError(f"cannot read MERGE_HEAD: {exc}") from exc


def _c_locale(without: frozenset[str] = frozenset()) -> dict[str, str]:
    """Return the environment git runs in: the caller's, in the C locale.

    The gates read git's messages ("not a git repository", "does not exist"),
    so they must stay untranslated whatever the user's locale.
    """
    kept = {k: v for k, v in os.environ.items() if k not in without}
    return {**kept, "LC_ALL": "C", "LANGUAGE": "C"}


def _call_git(
    args: list[str],
    cwd: Path,
    timeout: float = TIMEOUT,
    without: frozenset[str] = frozenset(),
) -> subprocess.CompletedProcess[str]:
    """Run git in the C locale; a git that cannot run stops the scan.

    The callers read git's messages ("not a git repository", a missing
    ref), so they must stay untranslated whatever the user's locale.
    """
    try:
        return run_text(args, cwd=cwd, timeout=timeout, env=_c_locale(without))
    except FileNotFoundError as exc:
        msg = f"git did not run ({' '.join(args[:3])}): {exc}"
        raise IncompleteScanError(msg) from exc
    except subprocess.TimeoutExpired as exc:
        # A failed call, never an answer: ``run`` callers read it as a
        # failure, ``resolve`` and ``_toplevel`` raise with this message.
        return subprocess.CompletedProcess(args, -1, "", f"timed out: {exc}")
    except UnicodeDecodeError as exc:
        raise GitError(f"git output is not valid UTF-8: {exc}") from exc


def work_tree_holding(directory: Path) -> Path | None:
    """Return the work tree git places ``directory`` in, asked there.

    The variables that name another repository (a hook's ``GIT_DIR``) are left
    out, so a repository nested in the caller's answers for itself.

    Raises:
        IncompleteScanError: Git refuses the repository there.
    """
    return _work_tree(directory, directory, checkoutroot.REDIRECTS)


def _work_tree(start: Path, where: Path, without: frozenset[str]) -> Path | None:
    """Ask git at ``where`` for its work tree; ``None`` outside any repository."""
    command = ["git", "rev-parse", "--show-toplevel"]
    result = _call_git(command, where, TIMEOUT, without)
    if result.returncode == 0:
        return Path(result.stdout.strip())
    if "not a git repository (or any" in result.stderr:
        return None
    detail = _detail(result.returncode, result.stderr)
    unplaced = _unplaced(where)
    cause = detail if unplaced is None else f"{unplaced} (git: {detail})"
    msg = f"git refused the repository at {start}: {cause}"
    raise IncompleteScanError(msg)


def _asked_from(where: Path) -> Path:
    """Return the directory git is asked from for the work tree holding ``where``.

    With ``GIT_DIR`` set and no ``GIT_WORK_TREE``, as in a hook of a linked
    worktree, git takes the directory it is run in as the top of the work tree,
    so asked from a package directory it would name that directory. Git runs
    the hook at the top: the working directory is asked for a directory below it.
    """
    hooked = "GIT_DIR" in os.environ and "GIT_WORK_TREE" not in os.environ
    below = hooked and where.resolve().is_relative_to(Path.cwd().resolve())
    return Path.cwd() if below else where


def _unplaced(where: Path) -> str | None:
    """Return why the nearest ``.git`` entry at or above ``where`` is unclassifiable.

    ``None`` when the search reaches a checkout root or the top first. Git's own
    refusal names the gitdir it could not use; this names the ``.git`` entry
    that points there, as the policy search does (``checkoutroot``).
    """
    here = where.absolute()  # a relative source would name a bare `.git`
    for directory in (here, *here.parents):
        try:
            if checkoutroot.ends_search(directory):
                return None
        except BoundaryError as exc:
            return str(exc)
    return None


def _mode(start: Path) -> int | None:
    """Return ``start``'s file mode, ``None`` only when it is not there.

    Python 3.14's ``Path.exists`` is ``False`` when ``stat`` fails for any
    reason; "cannot tell" (a permission error) is not "absent".
    """
    try:
        return start.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        msg = f"cannot tell whether {start} exists: {exc.strerror or exc}"
        raise IncompleteScanError(msg) from exc
