"""Failures a gate must report as a controlled non-zero, never a traceback."""

from __future__ import annotations


class StateError(Exception):
    """A gate's recorded state (baseline, audit log, config) is unreadable."""


class GitError(StateError):
    """A git command a gate depends on failed; a failed diff is never "no changes"."""


class BoundaryError(GitError, ValueError):
    """A ``.git`` entry cannot be classified, so no policy search may pass it.

    It is a ``ValueError`` too, so option parsing reports it as bad input.
    """


class IncompleteScanError(Exception):
    """A gate could not read all of its input; the run stops with exit 2.

    It is deliberately neither an ``OSError`` nor a ``StateError``: no gate's
    handler for an unreadable file may turn it into a scored error row or a
    plain FAIL, so it reaches the dispatcher, which names the cause.
    """
