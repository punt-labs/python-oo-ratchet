"""Physical portions of one import namespace, without a synthetic source tree."""

from __future__ import annotations

import fnmatch
import keyword
import logging
import os
import re
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from oo_ratchet.core.adapters.checkoutroot import CheckoutRoot
from oo_ratchet.core.adapters.presence import Presence, PresenceError

from .core.domain.errors import IncompleteScanError
from .core.domain.parsed import is_list, is_table

_LOG = logging.getLogger(__name__)


class _RootPattern:
    """Expand a configured source-root pattern, as ``Path.glob`` would.

    ``Path.glob`` skips a directory it cannot list, which would drop a
    namespace portion from the scan without a word. Here a directory the
    pattern needs to list raises ``IncompleteScanError`` instead.
    """

    @staticmethod
    def expand(pattern: Path, project: Path | None = None) -> list[Path]:
        """Return every path one absolute root pattern matches.

        The part of a pattern that is the ``project`` directory is a path, not a
        pattern: a project in ``p[1]`` must not match its neighbor ``p1``.
        """
        under = project is not None and pattern.is_relative_to(project)
        start = project if project and under else Path(pattern.anchor)
        found = [start]
        for part in pattern.relative_to(start).parts:
            found = [
                match for base in found for match in _RootPattern._step(base, part)
            ]
        return found

    @staticmethod
    def _step(base: Path, part: str) -> list[Path]:
        """Return the entries one pattern segment matches below ``base``."""
        if part == "**":
            return [base, *_RootPattern._directories_under(base)]
        if not set("*?[") & set(part):
            return _RootPattern._literal(base / part)
        return [
            base / name
            for name in _RootPattern.listing(base)
            if fnmatch.fnmatch(name, part)
        ]

    @staticmethod
    def _literal(path: Path) -> list[Path]:
        try:
            path.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as exc:
            raise _RootPattern._cannot_list(str(path.parent), exc) from exc
        return [path]

    @staticmethod
    def listing(directory: Path) -> list[str]:
        try:
            with os.scandir(directory) as entries:
                return [entry.name for entry in entries]
        except (FileNotFoundError, NotADirectoryError):
            return []
        except OSError as exc:
            raise _RootPattern._cannot_list(str(directory), exc) from exc

    @staticmethod
    def _directories_under(root: Path) -> Iterator[Path]:
        # Not ``root.is_dir()``: on 3.14 it is False when ``stat`` fails, so an
        # unreadable root would be skipped. A non-directory is ``_unreadable``'s.
        for directory, dirs, _ in root.walk(on_error=_RootPattern._unreadable):
            yield from (directory / name for name in dirs)

    @staticmethod
    def _unreadable(exc: OSError) -> None:
        if isinstance(exc, (FileNotFoundError, NotADirectoryError)):
            return  # ``**`` below a file, or a directory gone: nothing to match
        raise _RootPattern._cannot_list(str(exc.filename), exc) from exc

    @staticmethod
    def _cannot_list(name: str, exc: OSError) -> IncompleteScanError:
        return IncompleteScanError(f"cannot read {name}: {exc.strerror or exc}")


def _toml(file: Path) -> dict[str, object]:
    """Parse one TOML file; a decode error names the file."""
    try:
        return tomllib.loads(file.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{file}: {exc}") from exc


class _Discovery:
    """Find the project's own package when neither argv nor config names one.

    It guesses only what cannot be mistaken: the package named like the
    ``[project]`` name (however it is spelled), or the only code under
    ``src`` when that code is a package. Anything else is an error.
    """

    _base: Path

    def __new__(cls, base: Path) -> Self:
        self = super().__new__(cls)
        self._base = base
        return self

    def package(self) -> Path:
        """Return the package to scan and announce it, or raise ``ValueError``."""
        code = self._code()
        found = self._chosen(code, self._project_name())
        if not found.resolve().is_relative_to(self._base.resolve()):
            raise ValueError(f"{found} links outside the project checkout")
        if CheckoutRoot.ends_search(found):
            raise ValueError(f"{found} is its own checkout: pass it as src")
        _LOG.warning("no source named; scanning %s", found)
        return found

    @staticmethod
    def _chosen(code: dict[str, Path], name: str) -> Path:
        packages = _Discovery._packages(code)
        for match in _Discovery._spelled(code, name):
            return _Discovery._named(code[match], is_package=match in packages)
        if not packages:
            raise ValueError("the following arguments are required: src")
        if len(code) == 1:
            return next(iter(code.values()))
        names = ", ".join(sorted(code))
        raise ValueError(f"cannot choose among {names} under src: pass one as src")

    @staticmethod
    def _spelled(code: dict[str, Path], name: str) -> list[str]:
        """Return the one entry spelling the project's name, else nothing."""
        found = [n for n in code if _Discovery._normal(n) == name]
        return found if len(found) == 1 else []

    @staticmethod
    def _normal(name: str) -> str:
        """Return a name with case ignored and ``-``, ``_`` and ``.`` alike."""
        return re.sub(r"[-_.]+", "_", name).lower()

    @staticmethod
    def _packages(code: dict[str, Path]) -> set[str]:
        return {n for n, p in code.items() if Presence(p / "__init__.py").is_file()}

    @staticmethod
    def _named(entry: Path, *, is_package: bool) -> Path:
        """Return the code named like the project, which must be a package."""
        if not is_package:
            raise ValueError(f"{entry} is not a package: pass one as src")
        return entry

    def _code(self) -> dict[str, Path]:
        """Return each module or directory holding Python under ``src``, by name.

        Listing fails closed: an entry that cannot be listed raises rather than
        being skipped, so a readable sibling cannot stand in for it.
        """
        src = self._base / "src"
        return {
            name.removesuffix(".py"): src / name
            for name in _RootPattern.listing(src)
            if name.removesuffix(".py").isidentifier() and self._holds_code(src / name)
        }

    @staticmethod
    def _holds_code(entry: Path) -> bool:
        if not entry.is_dir():
            return entry.suffix == ".py"
        return bool(Sources.files(entry))

    def _project_name(self) -> str:
        """Return the ``[project]`` name, normalized, or ``""`` if none."""
        file = self._base / "pyproject.toml"
        if not Presence(file).is_file():
            return ""
        project = _toml(file).get("project", {})
        if not is_table(project):
            raise ValueError(f"{file}: [project] must be a table")
        name = project.get("name", "")
        if not isinstance(name, str):
            raise ValueError(f"{file}: [project] name must be a string")
        return _Discovery._normal(name)


@dataclass(frozen=True)
class Sources:
    """Join namespace directories while retaining their real file paths."""

    roots: tuple[Path, ...]
    namespace: str
    project: Path | None = None
    patterns: tuple[Path, ...] = ()

    def __post_init__(self) -> None:
        if not self.namespace.isidentifier() or keyword.iskeyword(self.namespace):
            raise ValueError("namespace must be a top-level Python identifier")
        if not self.roots:
            raise ValueError("namespace scan needs at least one root")
        for root in self.roots:
            if not root.is_dir() or root.name != self.namespace:
                raise ValueError(f"{root}: expected a directory named {self.namespace}")
        self._validate_modules()

    def _validate_modules(self) -> None:
        keys: dict[str, Path] = {}
        for path in self.files(self):
            key = self.key_for(path)
            if keys.setdefault(key, path) != path:
                raise ValueError(
                    f"duplicate module {self.namespace}.{key}: {keys[key]}, {path}"
                )
        if not keys:
            raise ValueError("namespace roots contain no Python modules")

    @property
    def anchor(self) -> Path:
        """Return the common ancestor used to find project configuration."""
        return Path(os.path.commonpath([p.absolute() for p in self.roots]))

    def owner(self, path: Path) -> Path:
        """Return the namespace portion containing a physical file."""
        return next(root for root in self.roots if path.is_relative_to(root))

    def key_for(self, path: Path) -> str:
        """Return a namespace-relative key, as in the legacy package layout."""
        parts = path.relative_to(self.owner(path)).with_suffix("").parts
        return ".".join(
            parts[:-1] if len(parts) > 1 and parts[-1] == "__init__" else parts
        )

    @staticmethod
    def path(target: Path | Sources) -> Path:
        """Return the physical scan anchor, leaving legacy targets unchanged."""
        return target.anchor if isinstance(target, Sources) else target

    @staticmethod
    def portions(target: Path | Sources) -> tuple[Path, ...]:
        """Return all physical roots, including a legacy single-file target."""
        return target.roots if isinstance(target, Sources) else (target,)

    @staticmethod
    def files(target: Path | Sources) -> list[Path]:
        """Enumerate each Python file once, retaining legacy discovery rules.

        A directory that cannot be listed raises ``IncompleteScanError``: a
        scan that silently skips part of the package would pass unmeasured code.
        """
        files: set[Path] = set()
        for root in Sources.portions(target):
            if root.is_file():
                files.add(root)
            elif root.is_dir():
                files.update(Sources._modules_under(root))
        return sorted(files)

    @staticmethod
    def _modules_under(root: Path) -> Iterator[Path]:
        """Yield every non-hidden ``*.py`` path below ``root``, failing closed.

        A directory named like a module is yielded too, as ``rglob`` did: the
        scorers fail on reading it rather than skip it.
        """
        for directory, dirs, names in root.walk(on_error=Sources._unreadable):
            yield from (
                directory / name
                for name in (*dirs, *names)
                if name.endswith(".py") and not name.startswith(".")
            )

    @staticmethod
    def _unreadable(exc: OSError) -> None:
        raise Sources._cannot_read(str(exc.filename), exc) from exc

    @staticmethod
    def _cannot_read(
        name: str, exc: OSError | UnicodeDecodeError
    ) -> IncompleteScanError:
        if isinstance(exc, UnicodeDecodeError):
            return IncompleteScanError(f"cannot read {name}: not UTF-8 ({exc.reason})")
        return IncompleteScanError(f"cannot read {name}: {exc.strerror or exc}")

    @staticmethod
    def text(path: Path) -> str:
        """Return one listed module's source; an unreadable module stops the scan.

        A module that cannot be read (permissions, not UTF-8, a directory named
        like a module) was not measured: the scan is incomplete, which is a
        different failure from a module that reads but does not parse.
        """
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise Sources._cannot_read(str(path), exc) from exc

    @staticmethod
    def present(path: Path) -> bool:
        """Return whether a source path is there; "cannot tell" stops the scan.

        Python 3.14's ``Path.exists`` answers ``False`` when ``stat`` fails, so
        a source under a directory the user cannot search would read as "Not
        found". That is an incomplete scan, not a missing source.
        """
        try:
            return Presence(path).exists()
        except PresenceError as exc:
            raise IncompleteScanError(str(exc)) from exc

    @classmethod
    def select(cls, roots: list[str], namespace: str | None) -> Path | Sources:
        """Resolve command-line or configured roots to a legacy Path or Sources."""
        if len(roots) == 1 and namespace is None:
            return Path(roots[0])
        config, base = cls._config()
        roots = roots or cls._configured(config, base)
        if cls._unselected(roots, namespace, config):
            return _Discovery(base).package()
        selected = cls._required(roots, namespace, config)
        paths = cls._paths(roots, base)
        return cls(
            tuple(sorted(paths)),
            selected,
            cls._project(base, paths),
            tuple(Path(root).resolve() for root in roots),
        )

    @staticmethod
    def _unselected(
        roots: list[str], namespace: str | None, config: dict[str, object]
    ) -> bool:
        """Return whether neither argv nor config says anything about the source."""
        return not (roots or namespace or config.keys() & {"roots", "namespace"})

    @staticmethod
    def _required(
        roots: list[str], namespace: str | None, config: dict[str, object]
    ) -> str:
        if not roots:
            raise ValueError("the following arguments are required: src")
        selected = namespace if namespace is not None else config.get("namespace")
        if not isinstance(selected, str):
            raise ValueError("multiple roots need --namespace or configured namespace")
        return selected

    @staticmethod
    def _project(base: Path, paths: set[Path]) -> Path | None:
        if not Presence(base / "pyproject.toml").is_file():
            return None
        return base if all(Sources._owned(base, p) for p in paths) else None

    @staticmethod
    def _owned(base: Path, path: Path) -> bool:
        """Return whether ``path`` is in ``base``'s checkout, not a nested one."""
        if not path.is_relative_to(base):
            return False
        rel = path.relative_to(base)
        below = (d for d in (rel, *rel.parents) if d.parts)
        return not any(CheckoutRoot.ends_search(base / d) for d in below)

    @staticmethod
    def _configured(config: dict[str, object], base: Path) -> list[str]:
        configured = config.get("roots", [])
        if not is_list(configured):
            raise ValueError("roots must be a list of nonempty path/glob strings")
        patterns = [p for p in configured if isinstance(p, str) and p]
        if len(patterns) != len(configured):
            raise ValueError("roots must be a list of nonempty path/glob strings")
        return [str(base / p) for p in patterns]

    @staticmethod
    def _paths(roots: list[str], project: Path) -> set[Path]:
        paths: set[Path] = set()
        for pattern in roots:
            matches = _RootPattern.expand(Path(pattern).absolute(), project)
            if not matches:
                raise ValueError(f"source root matches nothing: {pattern}")
            paths.update(p.resolve() for p in matches)
        return paths

    @staticmethod
    def _config() -> tuple[dict[str, object], Path]:
        for parent in (Path.cwd(), *Path.cwd().parents):
            if Presence(file := parent / "pyproject.toml").is_file():
                table = _toml(file)
                tool = table.get("tool", {})
                if not is_table(tool):
                    raise ValueError("[tool] must be a table")
                config = tool.get("oo-ratchet", {})
                if not is_table(config):
                    raise ValueError("[tool.oo-ratchet] must be a table")
                return config, parent
            if CheckoutRoot.ends_search(parent):
                break
        return {}, Path.cwd()

    def __str__(self) -> str:
        return ", ".join(str(root) for root in self.roots)
