"""The two scopes of ``enable`` and ``disable``, and the files each one owns."""

from __future__ import annotations

from enum import StrEnum


class Scope(StrEnum):
    """``local`` is one person's checkout, ignored; ``project`` is committed."""

    LOCAL = "local"
    PROJECT = "project"

    @property
    def home(self) -> str:
        """Return the scope's directory, from the repository root."""
        zone = ".punt-labs/local" if self is Scope.LOCAL else ".punt-labs"
        return f"{zone}/oo-ratchet"

    @property
    def host(self) -> str:
        """Return the file that imports the scope's guide."""
        return "CLAUDE.local.md" if self is Scope.LOCAL else "CLAUDE.md"

    @property
    def guide(self) -> str:
        """Return the path of the scope's deposited guide."""
        return f"{self.home}/CLAUDE.md"

    @property
    def marker(self) -> str:
        """Return the path of the file whose presence turns the scope on."""
        return f"{self.home}/enabled"

    @property
    def settings(self) -> str:
        """Return the Claude Code settings file of the scope."""
        name = "settings.local.json" if self is Scope.LOCAL else "settings.json"
        return f".claude/{name}"

    @property
    def record(self) -> str:
        """Return the path of the record of the permission rules ``enable`` added."""
        return f"{self.home}/granted.json"

    @property
    def line(self) -> str:
        """Return the scope's import line."""
        return f"@{self.guide}"


DISABLED = f"{Scope.LOCAL.home}/disabled"
"""Turns a project-enabled oo-ratchet off in one checkout."""

OPT_OUT = f"{Scope.PROJECT.home}/opt-out"
"""The project's committed decision that oo-ratchet stays off."""
