"""The modules of one scanned package, as imports are resolved against them."""

from __future__ import annotations

from typing import Self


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

    def absolute(self, parts: list[str], own: str) -> str | None:
        """Return the module, other than ``own``, an absolute dotted name imports.

        In a package only a name that starts with the package's own name is
        one: a bare ``logging`` is Python's module, not the package's
        ``logging.py``. In a flat folder a bare name is the sibling script.
        """
        top = parts[0]
        if self._flat and self.other(top, own):
            return top
        if top != self._name:
            return None
        inner = parts[1:]
        keys = (".".join(inner[:i]) for i in range(len(inner), 0, -1))
        return next((key for key in keys if self.other(key, own)), None)

    def other(self, key: str, own: str) -> str | None:
        """Return ``key`` when it is a module of the package other than ``own``.

        A relative name is the module its dots reach and no other: ``.types``
        in ``pkg/sub`` is never the root ``pkg/types.py``.
        """
        return key if key in self._modules and key != own else None
