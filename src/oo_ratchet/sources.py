"""Physical portions of one import namespace, without a synthetic source tree."""

from __future__ import annotations

import fnmatch
import io
import keyword
import logging
import os
import re
import tokenize
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from oo_ratchet.core.adapters import checkoutroot
from oo_ratchet.core.adapters.presence import Presence, PresenceError
from oo_ratchet.core.adapters.sparse import SparseCheckout

from .core.domain.errors import IncompleteScanError
from .core.domain.parsed import as_strings, is_table

_LOG = logging.getLogger(__name__)
_WILDCARDS = frozenset("*?[")


_SEVERAL_ROOTS = (
    "multiple roots need --namespace or configured namespace. For several "
    "directories of one package, pass --namespace NAME, or set namespace and "
    "roots in [tool.oo-ratchet]. For separate packages, run the command once "
    "for each package."
)


# Expand a configured source-root pattern, as ``Path.glob`` would.
#
# ``Path.glob`` skips a directory it cannot list, which would drop a
# namespace portion from the scan without a word. Here a directory the
# pattern needs to list raises ``IncompleteScanError`` instead.
def _expand_root_pattern(pattern: Path, project: Path | None = None) -> list[Path]:
    """Return every path one absolute root pattern matches.

    The part of a pattern that is the ``project`` directory is a path, not a
    pattern: a project in ``p[1]`` must not match its neighbor ``p1``.
    """
    start = Path(pattern.anchor)
    if project is not None and pattern.is_relative_to(project):
        start = project
    found = [start]
    for part in pattern.relative_to(start).parts:
        found = [match for base in found for match in _pattern_step(base, part)]
    return found


def _pattern_step(base: Path, part: str) -> list[Path]:
    """Return the entries one pattern segment matches below ``base``."""
    if part == "**":
        return [base, *_directories_under(base)]
    if not _WILDCARDS & set(part):
        return _literal_entry(base / part)
    return [base / name for name in _listing(base) if fnmatch.fnmatch(name, part)]


def _fixed_above(pattern: Path, project: Path) -> Path:
    """Return the deepest folder above ``pattern`` that no wildcard can move.

    The checkout holding it lists the roots a sparse checkout leaves off the
    disk, wherever the command runs. ``project`` is a path, not a pattern.
    """
    fixed = project if pattern.is_relative_to(project) else Path(pattern.anchor)
    for part in pattern.relative_to(fixed).parts[:-1]:
        if _WILDCARDS & set(part):
            break
        fixed /= part
    return fixed


def _literal_entry(path: Path) -> list[Path]:
    try:
        path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError as exc:
        raise _cannot_list(str(path.parent), exc) from exc
    return [path]


def _listing(directory: Path) -> list[str]:
    try:
        with os.scandir(directory) as entries:
            return [entry.name for entry in entries]
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError as exc:
        raise _cannot_list(str(directory), exc) from exc


def _directories_under(root: Path) -> Iterator[Path]:
    # Not ``root.is_dir()``: on 3.14 it is False when ``stat`` fails, so an
    # unreadable root would be skipped. A non-directory is ``_unreadable``'s.
    for directory, dirs, _ in root.walk(on_error=_unreadable):
        yield from (directory / name for name in dirs)


def _unreadable(exc: OSError) -> None:
    if isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        return  # ``**`` below a file, or a directory gone: nothing to match
    raise _cannot_list(str(exc.filename), exc) from exc


def _cannot_list(name: str, exc: OSError) -> IncompleteScanError:
    return IncompleteScanError(f"cannot read {name}: {exc.strerror or exc}")


def _toml(file: Path) -> dict[str, object]:
    """Parse one TOML file; a decode error names the file."""
    try:
        return tomllib.loads(file.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{file}: {exc}") from exc


def _settings(file: Path) -> dict[str, object]:
    """Return the ``[tool.oo-ratchet]`` table of one pyproject, empty if absent."""
    tool = _toml(file).get("tool", {})
    if not is_table(tool):
        raise ValueError("[tool] must be a table")
    config = tool.get("oo-ratchet", {})
    if not is_table(config):
        raise ValueError("[tool.oo-ratchet] must be a table")
    return config


def _discover_package(base: Path) -> Path:
    """Find the project's own package when neither argv nor config names one.

    It guesses only what cannot be mistaken: the package named like the
    ``[project]`` name (however it is spelled), or the only code under
    ``src`` when that code is a package. Anything else is an error.

    Return the package to scan and announce it, or raise ``ValueError``.
    """
    code = _code(base)
    found = _chosen(code, _project_name(base))
    if not found.resolve().is_relative_to(base.resolve()):
        raise ValueError(f"{found} links outside the project checkout")
    if checkoutroot.ends_search(found):
        raise ValueError(f"{found} is its own checkout: pass it as src")
    _LOG.warning("no source named; scanning %s", found)
    return found


def _chosen(code: dict[str, Path], name: str) -> Path:
    packages = _packages(code)
    for match in _spelled(code, name):
        return _named(code[match], is_package=match in packages)
    if not packages:
        raise ValueError("the following arguments are required: src")
    if len(code) == 1:
        return next(iter(code.values()))
    names = ", ".join(sorted(code))
    raise ValueError(f"cannot choose among {names} under src: pass one as src")


def _spelled(code: dict[str, Path], name: str) -> list[str]:
    """Return the one entry spelling the project's name, else nothing."""
    found = [n for n in code if _normal(n) == name]
    return found if len(found) == 1 else []


def _normal(name: str) -> str:
    """Return a name with case ignored and ``-``, ``_`` and ``.`` alike."""
    return re.sub(r"[-_.]+", "_", name).lower()


def _packages(code: dict[str, Path]) -> set[str]:
    return {
        n for n, p in code.items() if SparseCheckout(p / "__init__.py").holds_file()
    }


def _named(entry: Path, *, is_package: bool) -> Path:
    """Return the code named like the project, which must be a package."""
    if not is_package:
        raise ValueError(f"{entry} is not a package: pass one as src")
    return entry


def _code(base: Path) -> dict[str, Path]:
    """Return each module or directory holding Python under ``src``, by name.

    Listing fails closed: an entry that cannot be listed raises rather than
    being skipped, so a readable sibling cannot stand in for it.
    """
    src = base / "src"
    hidden = {f.relative_to(src).parts[0] for f in SparseCheckout(src).files()}
    return {
        name.removesuffix(".py"): src / name
        for name in hidden.union(_listing(src))
        if name.removesuffix(".py").isidentifier() and _holds_code(src / name)
    }


def _holds_code(entry: Path) -> bool:
    if not Sources.directory(entry):
        return entry.suffix == ".py"
    return bool(Sources.files(entry))


def _project_name(base: Path) -> str:
    """Return the ``[project]`` name, normalized, or ``""`` if none."""
    file = base / "pyproject.toml"
    if not Presence(file).is_file():
        return ""
    project = _toml(file).get("project", {})
    if not is_table(project):
        raise ValueError(f"{file}: [project] must be a table")
    name = project.get("name", "")
    if not isinstance(name, str):
        raise ValueError(f"{file}: [project] name must be a string")
    return _normal(name)


@dataclass(frozen=True)
class Sources:
    """Join namespace directories while retaining their real file paths."""

    roots: tuple[Path, ...]
    namespace: str
    project: Path | None = None
    patterns: tuple[Path, ...] = ()
    configured: bool = field(default=False, compare=False)
    """Whether the settings selected it: a command run here needs no source."""

    def __post_init__(self) -> None:
        if not self.namespace.isidentifier() or keyword.iskeyword(self.namespace):
            raise ValueError("namespace must be a top-level Python identifier")
        if not self.roots:
            raise ValueError("namespace scan needs at least one root")
        for root in self.roots:
            if not self.directory(root) or root.name != self.namespace:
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

    @staticmethod
    def directory(path: Path) -> bool:
        """Return whether a source directory is there, on disk or in the index."""
        return path.is_dir() or SparseCheckout(path).holds_directory()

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

        A file a sparse checkout leaves off the disk is listed with the rest.
        A directory that cannot be listed raises ``IncompleteScanError``: a
        scan that silently skips part of the package would pass unmeasured code.
        """
        files: set[Path] = set()
        for root in Sources.portions(target):
            if root.is_file():
                files.add(root)
            elif root.is_dir():
                files.update(Sources._modules_under(root))
            files.update(SparseCheckout(root).files())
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
            blob = SparseCheckout(path).contents()
            if blob is None:
                return path.read_text(encoding="utf-8")
            return io.TextIOWrapper(io.BytesIO(blob), encoding="utf-8").read()
        except (OSError, UnicodeDecodeError) as exc:
            raise Sources._cannot_read(str(path), exc) from exc

    @staticmethod
    def opened(path: Path) -> TextIO:
        """Open one listed module under its coding cookie, as ``tokenize.open``."""
        blob = SparseCheckout(path).contents()
        if blob is None:
            return tokenize.open(path)
        raw = io.BytesIO(blob)
        encoding, _ = tokenize.detect_encoding(raw.readline)
        raw.seek(0)
        return io.TextIOWrapper(raw, encoding)

    @staticmethod
    def present(path: Path) -> bool:
        """Return whether a source path is there; "cannot tell" stops the scan.

        Python 3.14's ``Path.exists`` answers ``False`` when ``stat`` fails, so
        a source under a directory the user cannot search would read as "Not
        found". That is an incomplete scan, not a missing source.
        """
        try:
            return Presence(path).exists() or bool(SparseCheckout(path).files())
        except PresenceError as exc:
            raise IncompleteScanError(str(exc)) from exc

    @classmethod
    def select(cls, roots: list[str], namespace: str | None) -> Path | Sources:
        """Resolve command-line or configured roots to a legacy Path or Sources."""
        if len(roots) == 1 and namespace is None:
            return Path(roots[0])
        named = bool(roots) or namespace is not None
        config, base = cls._config()
        roots = roots or cls._configured(config, base)
        if cls._unselected(roots, namespace, config):
            return _discover_package(base)
        selected = cls._required(roots, namespace, config)
        paths = cls._paths(roots, base)
        return cls(
            tuple(sorted(paths)),
            selected,
            cls._project(base, paths),
            tuple(Path(root).resolve() for root in roots),
            configured=not named,
        )

    @classmethod
    def declared(cls, project: Path) -> Sources | None:
        """Return what the settings of ``project`` select.

        ``None`` only when they declare no source at all.

        Raises:
            ValueError: the declaration is incomplete or selects nothing valid.
        """
        file = project / "pyproject.toml"
        if not Presence(file).is_file():
            return None
        config = _settings(file)
        if not config.keys() & {"roots", "namespace"}:
            return None
        namespace = config.get("namespace")
        roots = cls._configured(config, project)
        if not roots or not isinstance(namespace, str):
            raise ValueError(f"{file}: a source needs both roots and namespace")
        return cls(tuple(sorted(cls._paths(roots, project))), namespace, project)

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
            raise ValueError(_SEVERAL_ROOTS)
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
        return not any(checkoutroot.ends_search(base / d) for d in below)

    @staticmethod
    def _configured(config: dict[str, object], base: Path) -> list[str]:
        configured = as_strings(config.get("roots", []))
        if configured is None or not all(configured):
            raise ValueError("roots must be a list of nonempty path/glob strings")
        return [str(base / p) for p in configured]

    @staticmethod
    def _paths(roots: list[str], project: Path) -> set[Path]:
        paths: set[Path] = set()
        for pattern in roots:
            wanted = Path(pattern).absolute()
            matches = _expand_root_pattern(wanted, project)
            above = _fixed_above(wanted, project)
            matches += SparseCheckout(above).directories(wanted)
            if not matches:
                raise ValueError(f"source root matches nothing: {pattern}")
            paths.update(p.resolve() for p in matches)
        return paths

    @staticmethod
    def _config() -> tuple[dict[str, object], Path]:
        for parent in (Path.cwd(), *Path.cwd().parents):
            if Presence(file := parent / "pyproject.toml").is_file():
                return _settings(file), parent
            if checkoutroot.ends_search(parent):
                break
        return {}, Path.cwd()

    def __str__(self) -> str:
        return ", ".join(str(root) for root in self.roots)
