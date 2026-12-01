"""Shared setup for the incomplete-scan tests."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests seed baselines with ``--update``; under ``GITHUB_ACTIONS``
    every write refuses without ``--allow-ci-write``, so the seeding is run as
    a developer would run it."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
