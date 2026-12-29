"""Read a target's files and ruff configs, and build its suppression report."""

from __future__ import annotations

import tokenize
from pathlib import Path

from oo_ratchet.core.adapters.snapshot import Snapshot, WorkTree
from oo_ratchet.core.domain.errors import IncompleteScanError
from oo_ratchet.source_set import Source, SourceSelection

from .census import suppression_census
from .listing import RuffIgnores
from .report import SuppressionReport


def suppression_report(
    target: Source,
    project_root: Path | None = None,
    configs: Snapshot | None = None,
) -> SuppressionReport:
    """Count the suppressions of ``target`` and of the project's ruff configs.

    Discovers the Python files under ``target`` and returns the aggregated
    suppression report. ``project_root`` defaults to the current directory.
    ``configs`` is the repository state the ruff configs are read from, the
    directory ``project_root`` as it is now by default.
    """
    root = project_root if project_root is not None else Path.cwd()
    file_results = suppression_census(_read_all(target))
    pfi = RuffIgnores(WorkTree(root) if configs is None else configs)
    report = SuppressionReport.from_files(file_results, pfi.total, pfi.breakdown)
    # A namespace report keys files relative to the project root.
    return SourceSelection(target).select(
        lambda _: report,
        lambda _: SuppressionReport.rebased(report, str(root.resolve()) + "/", ""),
    )


def _read(path: Path) -> str:
    """Decode ``path`` honoring its PEP 263 coding cookie.

    Without a usable cookie, when the file cannot be opened, or when it is
    not UTF-8 (the default encoding), it is read again as strict UTF-8
    through ``SourceSelection.read_source``, which names the failure. A decode
    failure under another declared encoding means the source contradicts
    its own cookie. Either way it raises ``IncompleteScanError`` and the
    run exits 2; a file is never retried under an encoding it did not
    declare.
    """
    try:
        with tokenize.open(path) as f:
            return f.read()
    except (SyntaxError, OSError):
        return SourceSelection.read_source(path)
    except UnicodeDecodeError as exc:
        if exc.encoding.replace("_", "-").lower() in {"utf-8", "utf-8-sig"}:
            return SourceSelection.read_source(path)
        raise IncompleteScanError(
            f"cannot read {path}: not valid under its declared encoding ({exc.reason})"
        ) from exc


def _read_all(target: Source) -> dict[str, str]:
    return {str(p): _read(p) for p in SourceSelection(target).files()}
