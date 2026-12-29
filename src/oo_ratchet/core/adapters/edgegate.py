"""The layers gate wired to a repository: its operations, rendered."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.application.edgeops import EdgeCheck, EdgeUpdate
from oo_ratchet.core.application.edgeports import EdgePorts, Survey
from oo_ratchet.core.domain.edges import EdgeVerdict
from oo_ratchet.core.domain.errors import GitError
from oo_ratchet.source_set import Source, SourceSelection

from .edgecli import EdgeCli
from .edgerepo import EdgeRepo
from .edgestate import EdgeState
from .gatecli import GateCli
from .treeviews import WorkingTree

if TYPE_CHECKING:
    from .committedstate import GateRepo

Report = tuple[list[str], int]


class EdgeGate:
    """Run the layers gate's check and update in a repository.

    Each operation returns the report lines and the exit code. ``scan`` is the
    scanned package; ``git`` is built by ``repo`` for the package's directory.
    """

    _src: Source
    _scan: Survey
    _git: GateRepo
    _root: Path
    _state: EdgeState
    _views: EdgeCli

    def __new__(cls, src: Source, scan: Survey, git: GateRepo) -> Self:
        """Wire the gate to the repository ``git`` reads, and open its state.

        Raises:
            GitError: ``git`` is not inside a git repository.
            StateError: A legacy state file clashes with its new location, or
                the state directory is a link.
        """
        self = super().__new__(cls)
        root = git.root
        if root is None:
            raise GitError("not inside a git repository")
        self._src = src
        self._scan = scan
        self._git = git
        self._root = root
        self._state = EdgeState(root)
        self._views = EdgeCli()
        return self

    @classmethod
    def repo(cls, src: Source) -> GateRepo:
        """Return the git adapter for the repository holding ``src``."""
        start = SourceSelection(src).start_dir or Path.cwd()
        return EdgeState.history(start)

    def check(
        self,
        *,
        base_ref: str | None,
        require_base: bool,
        tripwire: bool,
        allow_config_change: bool,
        advise: bool = False,
    ) -> Report:
        """Compare the scan with the baseline and the base."""
        check = EdgeCheck(self._open())
        return self._report(
            check.run(
                self._scan,
                base_ref=base_ref,
                require_base=require_base,
                tripwire=tripwire,
                allow_config_change=allow_config_change,
            ),
            advise=advise,
        )

    def update(
        self, *, allow_ci_write: bool, source: str | None, config_change: bool
    ) -> Report:
        """Write the scan's violations as the baseline, never adding one."""
        ports = self._open(tree=WorkingTree(self._root))
        refusal = GateCli.write_blocked(allow_ci_write=allow_ci_write)
        if refusal is not None:
            return self._report(EdgeVerdict(refusal))
        update = EdgeUpdate(ports)
        return self._report(
            update.run(self._scan, source=source, config_change=config_change)
        )

    def _open(self, tree: WorkingTree | None = None) -> EdgePorts:
        """Build the ports; a corrupt in-tree baseline fails here."""
        root = self._root
        history = EdgeRepo(self._git, root, self._src, self._state.baseline_file)
        store = self._state.baseline()
        audit = self._state.audit()
        return EdgePorts(
            history,
            store,
            audit,
            tree or _NoTree(),
            history.code(root, self._src, history).tightened,
        )

    def _report(self, result: EdgeVerdict, *, advise: bool = False) -> Report:
        lines = [
            *self._views.text(result),
            *self._views.advice(result.failures, advise=advise),
        ]
        return lines, self._views.exit_code(result, advise=advise)


class _NoTree:
    """The checkout of a check, which never asks whether a package exists."""

    def has_package(self, name: str) -> bool:
        """Fail: a check has no working tree to read."""
        raise GitError(f"no working tree was read for package {name!r}")
