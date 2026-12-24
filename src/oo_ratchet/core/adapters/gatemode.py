"""Read a gate's ``mode`` from ``[tool.oo-ratchet.<gate>]`` in pyproject.toml."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import NamedTuple

from oo_ratchet.core.domain.errors import GitError
from oo_ratchet.core.domain.mode import Mode, ModeError
from oo_ratchet.core.domain.parsed import is_table
from oo_ratchet.source_set import Source, SourceSelection

from .gitrepo import GitRepo
from .presence import Presence

# The gates that read the same pyproject for their own settings and fail with
# their own message when it is unreadable; ``oo`` reads none, so the mode lookup
# is the only reader and reports it.
READS_OWN_CONFIG = frozenset({"coupling", "suppressions", "layers"})

# The gates whose table holds nothing but ``mode``: any other key is a typo.
# ``coupling`` and ``layers`` validate their own tables.
MODE_ONLY = frozenset({"oo", "suppressions"})


class Chosen(NamedTuple):
    """The mode a run uses, and whether the change's own ``advise`` was held back."""

    mode: Mode
    held_back: bool


class _Config(NamedTuple):
    """Where a gate reads its settings: the file, and the repository for a check."""

    repo: GitRepo | None
    head: Path | None
    walk_from: Path


class GateMode:
    """The mode a project sets for one gate; enforce when it sets none."""

    HELD_BACK = "mode advise in this change is not effective until it is on the base"

    @staticmethod
    def choose(src: Source, gate: str, base_ref: str | None, *, check: bool) -> Chosen:
        """Return the mode for a run of ``gate`` on the source ``src``.

        The mode comes from the pyproject the gate reads its own settings from.
        It is the working tree's. A ``check`` also reads the mode at the base
        commit and the stricter of the two wins, so a change cannot switch its
        own gate off: ``advise`` takes effect once it is on the base. With no
        resolvable base the change is enforced: a base that cannot be read
        cannot vouch for ``advise``.
        """
        try:
            config = GateMode._config(src, gate, check=check)
        except OSError:
            return Chosen(Mode.ENFORCE, held_back=False)  # the gate reports it
        head = GateMode._head(config, gate, check=check)
        if head is Mode.ENFORCE or not check:
            return Chosen(head, held_back=False)
        if GateMode._base(config, gate, base_ref) is Mode.ENFORCE:
            return Chosen(Mode.ENFORCE, held_back=True)
        return Chosen(head, held_back=False)

    @staticmethod
    def _config(src: Source, gate: str, *, check: bool) -> _Config:
        """Return the file the gate reads its settings from, as the gate finds it.

        ``layers`` takes the nearest pyproject above its source; the other gates
        take the repository root's (else the working directory's).
        """
        if gate == "layers":
            selection = SourceSelection(src)
            anchor = selection.config_anchor
            repo = (
                GitRepo.stateless(selection.start_dir or Path.cwd()) if check else None
            )
            return _Config(
                repo,
                selection.layer_settings(parse=False).path,
                anchor if Presence(anchor).is_dir() else anchor.parent,
            )
        repo = GitRepo.stateless(Path.cwd())
        root = repo.root or Path.cwd()
        return _Config(repo, root / "pyproject.toml", root)

    @staticmethod
    def _head(config: _Config, gate: str, *, check: bool) -> Mode:
        """Return the working tree's mode.

        On a ``check`` of a gate that reads no pyproject itself (``oo``), a file
        that cannot be read or parsed is an error (``ModeError``), in every mode;
        the other gates fail with their own message. A pyproject that is a symlink,
        or lies outside the repository, is never trusted to set ``advise``: the
        run is enforced.
        """
        try:
            document = GateMode._document(config, check=check)
        except (OSError, ValueError) as exc:  # decode and TOML errors included
            if gate in READS_OWN_CONFIG or not check:
                return Mode.ENFORCE  # the gate reports it, or nothing is decided
            raise ModeError(f"{config.head}: cannot read its mode: {exc}") from exc
        if document is None:
            return Mode.ENFORCE
        return GateMode._declared(document, gate)

    @staticmethod
    def _document(config: _Config, *, check: bool) -> dict[str, object] | None:
        """Return the parsed pyproject; ``None`` when it is not trusted.

        The probe sits here, inside ``_head``'s error handling, so a file that
        cannot be checked fails the same way as one that cannot be read.
        """
        path = config.head
        if path is None or not Presence(path).is_file():
            return {}
        if check and not GateMode._trusted(config.repo, path):
            return None
        return tomllib.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _declared(document: dict[str, object], gate: str) -> Mode:
        """Return the mode the working tree's pyproject declares for ``gate``."""
        top = GateMode._section(document, "tool", "oo-ratchet")
        if "mode" in top:
            raise ModeError(
                f"[tool.oo-ratchet]: mode belongs under [tool.oo-ratchet.{gate}]"
            )
        table = GateMode._section(top, gate)
        extra = sorted(set(table) - {"mode"}) if gate in MODE_ONLY else []
        if extra:
            raise ModeError(f"[tool.oo-ratchet.{gate}]: unknown keys {extra}")
        raw = GateMode._setting(table, gate)
        if raw is None:
            return Mode.ENFORCE
        return Mode.parse(raw, f"[tool.oo-ratchet.{gate}]")

    @staticmethod
    def _setting(table: dict[str, object], gate: str) -> object:
        """Return the ``mode`` value; ``None`` when absent or a layer named ``mode``."""
        raw = table.get("mode")
        return None if gate == "layers" and isinstance(raw, dict) else raw

    @staticmethod
    def _trusted(repo: GitRepo | None, path: Path) -> bool:
        """Return whether ``path`` is a regular file inside the repository."""
        root = repo.root if repo is not None else None
        if root is None:
            return True  # no repository: nothing to hold the file to
        return not path.is_symlink() and path.resolve().is_relative_to(root.resolve())

    @staticmethod
    def _base(config: _Config, gate: str, base_ref: str | None) -> Mode:
        """Return the mode at the base commit; enforce when there is no readable base.

        The base's pyproject is found by walking the gate's repository-relative
        directories in the base tree, never from the working tree's files.
        """
        repo = config.repo
        if repo is None or repo.root is None:
            return Mode.ENFORCE  # no repository: the gate run reports a named ref
        ref = repo.resolve(base_ref)
        if ref is None:
            return Mode.ENFORCE  # a base that cannot be read cannot vouch for advise
        try:
            rel = config.walk_from.resolve().relative_to(repo.root.resolve())
            text = GateMode._text(repo, ref, rel)
        except ValueError:
            return Mode.ENFORCE  # outside the repository: never trusted
        except GitError:
            return Mode.ENFORCE  # a failed git call never loosens the gate
        return GateMode._in_text(text, gate)

    @staticmethod
    def _text(repo: GitRepo, ref: str, rel: Path) -> str | None:
        """Return the nearest pyproject at ``ref``, from ``rel`` up to the root."""
        for directory in (rel, *rel.parents):
            found = repo.show(ref, (directory / "pyproject.toml").as_posix())
            if found is not None:
                return found
        return None

    @staticmethod
    def _in_text(text: str | None, gate: str) -> Mode:
        """Return the mode a committed pyproject sets; enforce when it sets none."""
        try:
            document = tomllib.loads(text) if text is not None else {}
            table = GateMode._section(document, "tool", "oo-ratchet", gate)
            raw = GateMode._setting(table, gate)
            return Mode.ENFORCE if raw is None else Mode.parse(raw, gate)
        except (ValueError, ModeError):
            return Mode.ENFORCE

    @staticmethod
    def _section(node: object, *keys: str) -> dict[str, object]:
        for key in keys:
            if not is_table(node) or key not in node:
                return {}
            node = node[key]
        return node if is_table(node) else {}
