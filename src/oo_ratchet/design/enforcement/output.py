"""One design request: a plain scan or a shadow comparison, optionally enforced."""

from __future__ import annotations

import json
import logging
import os.path
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Self

from oo_ratchet.core.adapters.gitrepo import GitRepo
from oo_ratchet.core.domain.errors import GitError
from oo_ratchet.core.domain.findings import Rules
from oo_ratchet.design.comparison import ShadowMetrics
from oo_ratchet.design.scan import DesignScanner
from oo_ratchet.design.shadow_report import ShadowReport
from oo_ratchet.design.shadow_scan import ShadowScan
from oo_ratchet.oo.tree import Scorer
from oo_ratchet.source_history import SourceHistory
from oo_ratchet.source_set import Source, SourceSelection

if TYPE_CHECKING:
    from collections.abc import Generator

    from oo_ratchet.core.domain.design_result import DesignResult

logger = logging.getLogger(__name__)

_CHECKOUT_TIMEOUT = 300


class _ShadowTree:
    """Resolve a base commit and check it out as an isolated detached tree."""

    _git: GitRepo

    def __new__(cls, start: Path) -> Self:
        """Bind to the repository that contains ``start``."""
        self = super().__new__(cls)
        self._git = GitRepo.stateless(start)
        return self

    def root_over(self, paths: list[Path], message: str) -> Path:
        """Return the repository root, or raise ``GitError(message)``."""
        root = self._git.root
        if root is None or not all(p.is_relative_to(root) for p in paths):
            raise GitError(message)
        return root

    def fork_point(self, ref: str) -> str:
        """Return the commit where ``ref`` diverges from HEAD."""
        commit = self._git.resolve(ref)
        out = self._git.run(["merge-base", commit, "HEAD"]) if commit else None
        if not out or not out.strip():
            raise GitError("--base-ref has no resolvable merge base with HEAD")
        return out.strip()

    def renames(self, base: str) -> dict[str, str]:
        """Return the paths renamed since ``base``, as new path to old path."""
        return self._git.changes_since(base).renames

    @contextmanager
    def checkout(self, base: str) -> Generator[Path]:
        """Yield the detached base tree without touching the caller's checkout."""
        root = self._git.root
        if root is None:
            raise GitError("--base-ref requires a git repository")
        temporary = TemporaryDirectory(prefix="oo-shadow-")
        tree = Path(temporary.name) / root.name
        try:
            with temporary:
                args = ["worktree", "add", "--quiet", "--detach", str(tree), base]
                if self._git.run(args, _CHECKOUT_TIMEOUT) is None:
                    raise GitError("--base-ref cannot check out the merge base")
                yield tree
        finally:
            self._unregister(tree)

    def _unregister(self, tree: Path) -> None:
        listing = self._git.run(["worktree", "list", "--porcelain", "-z"])
        if listing is None:
            raise GitError("--base-ref cannot inspect merge-base worktrees")
        record = next(
            (
                r
                for r in listing.split("\0\0")
                if r.split("\0")[0] == f"worktree {tree}"
            ),
            "",
        )
        if not record:
            return
        locked = any(
            f == "locked" or f.startswith("locked ") for f in record.split("\0")
        )
        if locked and self._git.run(["worktree", "unlock", str(tree)]) is None:
            raise GitError("--base-ref cannot unlock the merge-base worktree")
        if self._git.run(["worktree", "remove", str(tree)]) is None:
            raise GitError("--base-ref cannot unregister the merge-base worktree")


class _ShadowTrees:
    """Build the shadow scan of a tree from the concrete source and scorer."""

    @staticmethod
    def scan(
        source: Source,
        repo: Path,
        layers: Path | None,
        *,
        package_name: str | None = None,
    ) -> ShadowScan:
        """Return the scan of ``source`` inside ``repo``."""
        tree = SourceSelection(source)
        return ShadowScan(
            tree, repo, layers, Scorer(tree, repo), package_name=package_name
        )


class _NamespaceShadow:
    """Measure a joined namespace on both sides of the merge base."""

    _report: ShadowReport

    def __new__(cls, source: SourceSelection, layers: Path | None, ref: str) -> Self:
        """Scan the namespace at the merge base with ``ref`` and in the working tree.

        Raises:
            GitError: the roots are not inside one git repository, ``ref`` has
                no merge base with HEAD, or the base cannot be checked out.
            IncompleteScanError: git refuses the repository (dubious
                ownership, a broken ``.git``).
            ValueError: a file in either tree is unreadable or unparseable.
            LayerConfigError: the layer table is invalid.
        """
        self = super().__new__(cls)
        git = _ShadowTree(source.anchor)
        root = git.root_over(
            list(source.roots),
            "--base-ref namespace roots must be inside one git repository",
        )
        base = git.fork_point(ref)
        renames = git.renames(base)
        override = layers.resolve() if layers is not None else None
        with git.checkout(base) as tree:
            before = _ShadowTrees.scan(
                SourceSelection(
                    SourceHistory(source.target).at_base(root, tree, renames)
                ),
                tree,
                override,
                package_name=source.package_name,
            )
        after = _ShadowTrees.scan(
            source, root, override, package_name=source.package_name
        )
        self._report = ShadowReport(
            before.changes_to(after),
            ShadowMetrics(
                SourceHistory.metrics(before.metrics, renames), after.metrics
            ),
            base,
        )
        return self

    @property
    def report(self) -> ShadowReport:
        """Return the measured namespace comparison."""
        return self._report


class _DesignReport:
    """Group findings by rule, with counts and the most-flagged files."""

    _result: DesignResult

    def __new__(cls, result: DesignResult) -> Self:
        """Bind the design ``result`` that ``to_text`` and ``to_json`` format."""
        self = super().__new__(cls)
        self._result = result
        return self

    def to_json(self) -> str:
        """Return the report as a JSON document."""
        result = self._result
        return json.dumps(
            {
                "advisory": True,
                "files_scanned": result.files,
                "counts": result.counts(),
                "findings": [f.as_dict() for f in result.findings],
                "skipped": [str(p) for p in result.skipped],
            },
            indent=2,
        )

    def to_text(self) -> str:
        """Return the report as grouped, human-readable lines."""
        result = self._result
        lines = [
            (
                f"oo-ratchet design (advisory, never fails): {len(result.findings)} "
                f"finding(s) in {result.files} file(s)"
            ),
        ]
        for rule, count in result.counts().items():
            lines.extend(self._section(rule, count))
        lines.extend(f"\nskipped (unparseable): {p}" for p in result.skipped)
        return "\n".join(lines) + "\n"

    def _section(self, rule: str, count: int) -> list[str]:
        """Return the heading and finding lines of one rule."""
        return [
            f"\n{rule} ({count}): {Rules(rule).description}",
            *(
                f"  {f.path}:{f.line}  {f.symbol}  -- {f.detail}"
                for f in self._result.findings
                if f.rule == rule
            ),
        ]


class _LegacyShadow:
    """Use measured merge-base debt rather than a mutable baseline file."""

    _report: ShadowReport

    def __new__(cls, source: Path, layers: Path | None, ref: str) -> Self:
        """Scan ``source`` at the merge base with ``ref`` and in the working tree.

        Raises:
            GitError: ``source`` is not in a git repository, ``ref`` has no
                merge base with HEAD, or the base cannot be checked out.
            IncompleteScanError: git refuses the repository (dubious
                ownership, a broken ``.git``).
            ValueError: a file in either tree is unreadable or unparseable.
            LayerConfigError: the layer table is invalid.
        """
        self = super().__new__(cls)
        source = Path(os.path.normpath(source.absolute()))
        git = _ShadowTree(source)
        root = git.root_over([], "--base-ref requires a git repository")
        relative = source.resolve().relative_to(root)
        base = git.fork_point(ref)
        override = layers.resolve() if layers is not None else None
        with git.checkout(base) as tree:
            before = _ShadowTrees.scan(
                tree / relative, tree, override, package_name=source.name
            )
        after = _ShadowTrees.scan(source, root, override, package_name=source.name)
        self._report = ShadowReport(
            before.changes_to(after),
            ShadowMetrics(before.metrics, after.metrics),
            base,
        )
        return self

    @property
    def report(self) -> ShadowReport:
        """Return the measured, advisory comparison."""
        return self._report


class _DesignInput:
    """Hand the design gate the report of the scan its flags ask for."""

    @staticmethod
    def report(
        source: Source, layers: Path | None, ref: str | None
    ) -> _DesignReport | ShadowReport:
        """Return the plain scan, or with ``ref`` the merge-base comparison."""
        selection = SourceSelection(source)
        if ref is None:
            return _DesignReport(DesignScanner(selection, layers).result)
        return selection.select(
            lambda path: _LegacyShadow(path, layers, ref).report,
            lambda _: _NamespaceShadow(selection, layers, ref).report,
        )


class DesignRun:
    """Scan once, render the report, and name the findings ``design check`` blocks.

    A plain scan blocks nothing. A shadow comparison blocks on each added key of
    a gate-capable rule, read from the documented JSON ``tier0`` and ``tier1``
    ``added`` lists.
    """

    _text: str
    _json: str
    _blocking: list[str]

    def __new__(
        cls, source: Source, layers: Path | None, ref: str | None, *, enforce: bool
    ) -> Self:
        """Scan ``source`` and keep the text, JSON and blocking findings.

        With ``enforce`` the scan compares against ``ref`` and the findings
        it added block.

        Raises:
            ValueError: ``enforce`` is set and ``ref`` is None, or a file in
                either tree is unreadable or unparseable.
            GitError: the source is not in a git repository, ``ref`` has no
                merge base with HEAD, or the base cannot be checked out.
            IncompleteScanError: git refuses the repository (dubious
                ownership, a broken ``.git``).
            LayerConfigError: the layer table is invalid.
        """
        self = super().__new__(cls)
        report = _DesignInput.report(
            source, layers, cls._required(ref) if enforce else ref
        )
        self._text = report.to_text()
        self._json = report.to_json()
        self._blocking = cls._added(self._json) if enforce else []
        return self

    @staticmethod
    def _required(ref: str | None) -> str:
        if ref is None:
            msg = "design check needs --base-ref"
            raise ValueError(msg)
        return ref

    @staticmethod
    def _keys(document: str) -> list[dict[str, str]]:
        tiers = json.loads(document)
        return [k for tier in ("tier0", "tier1") for k in tiers[tier]["added"]]

    @classmethod
    def _added(cls, document: str) -> list[str]:
        return [
            f"({k['rule']}, {k['module']}, {k['symbol']})"
            for k in cls._keys(document)
            if k["rule"] in Rules.GATE_CAPABLE
        ]

    def render(self, *, as_json: bool) -> str:
        """Return the report in the requested format."""
        return self._json + "\n" if as_json else self._text

    def status(self) -> int:
        """Return 1 and name the blocking keys on stderr, else 0."""
        if not self._blocking:
            return 0
        logger.info(
            "Design findings enforced: %d added gate-capable", len(self._blocking)
        )
        sys.stderr.write(
            f"oo-ratchet design check: {len(self._blocking)} added "
            f"gate-capable finding(s): {', '.join(self._blocking)}\n"
        )
        return 1
