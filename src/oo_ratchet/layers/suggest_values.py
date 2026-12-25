"""The plain values a ring suggestion passes between its steps."""

from __future__ import annotations

from dataclasses import dataclass

RINGS = ("entry", "adapters", "application", "domain")


@dataclass(frozen=True, slots=True)
class Intent:
    """A ring someone declared or named, and the source that says so.

    ``ring`` is ``None`` when the source could not be used; ``source`` then
    says why.
    """

    ring: str | None
    source: str

    def checked_against(self, tabled: str | None) -> Intent:
        """Return this marker's intent, unusable when the layers table differs.

        ``tabled`` is the ring ``[tool.oo-ratchet.layers]`` gives the module. A
        marker that is unusable already keeps its own reason.
        """
        if self.ring is None or not tabled or self.ring == tabled:
            return self
        why = f"declarations disagree: __ring__ {self.ring}, "
        return Intent(None, f"{why}[tool.oo-ratchet.layers] {tabled}")


@dataclass(frozen=True, slots=True)
class ModuleFacts:
    """The evidence for one module: sorted, so every report is reproducible.

    ``forced`` is why the module cannot be placed at all, when it cannot.
    ``marker`` is the string a module-level ``__ring__`` constant holds, and
    ``marker_problem`` says why a ``__ring__`` could not be used.
    """

    name: str
    io: tuple[str, ...]
    entry: tuple[str, ...]
    imports: tuple[str, ...]
    forced: str | None = None
    root: bool = False
    marker: str | None = None
    marker_problem: str | None = None

    @property
    def entry_text(self) -> str:
        """Return the entry evidence as one comma-separated line."""
        return ", ".join(self.entry)

    @property
    def evidenced(self) -> bool:
        """Return whether a placeable non-root module shows entry evidence."""
        return bool(self.entry) and not self.forced and not self.root

    @property
    def placeable_root(self) -> bool:
        """Return whether this is a package root that can be placed."""
        return self.root and not self.forced

    def marker_intent(self) -> Intent | None:
        """Return the intent a module-level ``__ring__`` constant states, or why not."""
        if self.marker_problem:
            return Intent(None, self.marker_problem)
        return self._stated_marker()

    def _stated_marker(self) -> Intent | None:
        if self.marker is None:
            return None
        if self.marker not in RINGS:
            named = ", ".join(RINGS)
            return Intent(None, f"__ring__ {self.marker!r} is not one of {named}")
        return Intent(self.marker, "__ring__ marker")


@dataclass(frozen=True, slots=True)
class Verdict:
    """A module's suggested ring and why.

    ``ring`` is ``None`` for a module with no ring. ``conflict`` then says the
    module's intent disagrees with its import evidence, as opposed to there
    being no intent at all. ``intended`` says the ring came from a declaration
    or a package name, not from entry evidence.
    """

    ring: str | None
    why: str
    conflict: bool = False
    intended: bool = False
