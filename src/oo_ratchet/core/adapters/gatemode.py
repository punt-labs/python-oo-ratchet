"""Read a gate's ``mode`` from ``[tool.oo-ratchet.<gate>]`` in pyproject.toml."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import NamedTuple

from oo_ratchet.core.domain.errors import GitError
from oo_ratchet.core.domain.mode import Mode, ModeError

from .gitrepo import GitRepo
from .layertablefile import LayerTableFile

# The gates whose table holds nothing but ``mode``: any other key is a typo.
# ``coupling`` and ``layers`` validate their own tables.
MODE_ONLY = frozenset({"oo", "suppressions"})


class Chosen(NamedTuple):
    """The mode a run uses, and whether the change's own ``advise`` was held back."""

    mode: Mode
    held_back: bool


class GateMode:
    """The mode a project sets for one gate; enforce when it sets none."""

    HELD_BACK = "mode advise in this change is not effective until it is on the base"

    @staticmethod
    def choose(anchor: Path, gate: str, base_ref: str | None, *, check: bool) -> Chosen:
        """Return the mode for a run of ``gate`` on the source at ``anchor``.

        The mode is the working tree's. A ``--check`` also reads the mode at the
        base commit and the stricter of the two wins, so a change cannot switch
        its own gate off: ``advise`` takes effect once it is on the base. With
        no resolvable base there is nothing earlier to hold the change to.
        """
        head = GateMode._head(anchor, gate)
        if head is Mode.ENFORCE or not check:
            return Chosen(head, held_back=False)
        base = GateMode._base(anchor, gate, base_ref)
        if base is Mode.ENFORCE:
            return Chosen(Mode.ENFORCE, held_back=True)
        return Chosen(head, held_back=False)

    @staticmethod
    def _head(anchor: Path, gate: str) -> Mode:
        """Return the working tree's mode; an unreadable pyproject sets none."""
        try:
            path = LayerTableFile.nearest(anchor)
            document = tomllib.loads(path.read_text(encoding="utf-8")) if path else {}
        except (OSError, UnicodeError, tomllib.TOMLDecodeError):
            return Mode.ENFORCE
        top = GateMode._section(document, "tool", "oo-ratchet")
        if "mode" in top:
            raise ModeError(
                f"[tool.oo-ratchet]: mode belongs under [tool.oo-ratchet.{gate}]"
            )
        table = GateMode._section(top, gate)
        extra = sorted(set(table) - {"mode"}) if gate in MODE_ONLY else []
        if extra:
            raise ModeError(f"[tool.oo-ratchet.{gate}]: unknown keys {extra}")
        if "mode" not in table:
            return Mode.ENFORCE
        return Mode.parse(table["mode"], f"[tool.oo-ratchet.{gate}]")

    @staticmethod
    def _base(anchor: Path, gate: str, base_ref: str | None) -> Mode | None:
        """Return the mode at the base commit; ``None`` when there is no base."""
        repo = GitRepo.stateless(anchor)
        ref = repo.resolve(base_ref)
        path = LayerTableFile.nearest(anchor)
        if ref is None or repo.root is None or path is None:
            return None
        try:
            relative = path.resolve().relative_to(repo.root.resolve()).as_posix()
            text = repo.show(ref, relative)
        except ValueError:
            return None
        except GitError:
            return Mode.ENFORCE  # a failed git call never loosens the gate
        return GateMode._in_text(text, gate)

    @staticmethod
    def _in_text(text: str | None, gate: str) -> Mode:
        """Return the mode a committed pyproject sets; enforce when it sets none."""
        try:
            document = tomllib.loads(text) if text is not None else {}
            table = GateMode._section(document, "tool", "oo-ratchet", gate)
            return Mode.parse(table.get("mode", "enforce"), gate)
        except (tomllib.TOMLDecodeError, ModeError):
            return Mode.ENFORCE

    @staticmethod
    def _section(node: object, *keys: str) -> dict[str, object]:
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return {}
            node = node[key]
        return node if isinstance(node, dict) else {}
