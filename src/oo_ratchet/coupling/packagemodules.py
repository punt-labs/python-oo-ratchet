"""The modules of one scanned package, as imports are resolved against them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from oo_ratchet.core.domain.modules import ModuleIndex


class PackageModules:
    """The modules of one scanned package, and which of them a written name is."""

    _modules: frozenset[str]
    _name: str
    _flat: bool

    def __new__(cls, modules: frozenset[str], name: str, *, flat: bool) -> Self:
        """Hold the module keys ``modules`` of the package ``name``.

        ``flat`` is true when the modules are a folder of scripts with no
        root ``__init__.py`` and no declared namespace: there Python finds a
        bare ``import sibling`` next to the script.
        """
        self = super().__new__(cls)
        self._modules = modules
        self._name = name
        self._flat = flat
        return self

    @classmethod
    def from_index(cls, index: ModuleIndex) -> Self:
        """Hold the modules, the name and the flat setting of ``index``."""
        keys = frozenset(module.key for module in index.modules())
        return cls(keys, index.package_name, flat=index.source.flat)

    def __contains__(self, key: object) -> bool:
        """Return whether ``key`` is the key of one of the package's modules."""
        return key in self._modules

    def is_root(self, parts: list[str]) -> bool:
        """Return whether the dotted name ``parts`` is the package itself."""
        return parts == [self._name]

    def absolute(self, parts: list[str], own: str) -> str | None:
        """Return the module, other than ``own``, an absolute dotted name imports.

        In a package only a name that starts with the package's own name is
        one: a bare ``logging`` is Python's module, not the package's
        ``logging.py``. In a flat folder a bare name is the sibling script,
        and a dotted one reaches into the folder's subfolders.
        """
        found = self._longest(parts, own) if self._flat else None
        if found is None and parts[0] == self._name:
            found = self._longest(parts[1:], own)
        return found

    def _longest(self, parts: list[str], own: str) -> str | None:
        """Return the module with the longest dotted prefix of ``parts``."""
        keys = (".".join(parts[:i]) for i in range(len(parts), 0, -1))
        return next((key for key in keys if key in self._modules and key != own), None)
