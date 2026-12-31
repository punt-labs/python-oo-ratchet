"""The permission rules oo-ratchet adds to a Claude Code settings file.

The set is punt-kit's ``permissions.md`` PERM-14: a broad allow for the command
line and the skills, and ``ask`` for what installs or uninstalls. Turning
oo-ratchet on or off never asks. ``Grant`` records the rules a run really added,
so no run takes out one a person had before.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from typing import Self, cast

_LISTS = ("allow", "ask")
_RULES: dict[str, tuple[str, ...]] = {
    "allow": ("Bash(oo-ratchet:*)", "Skill(oo-ratchet:*)"),
    "ask": (
        "Bash(oo-ratchet install:*)",
        "Bash(oo-ratchet uninstall:*)",
        "Skill(oo-ratchet:setup)",
    ),
}
_RETIRED_ASK = (
    "Bash(oo-ratchet disable:*)",
    "Bash(oo-ratchet enable:*)",
    "Skill(oo-ratchet:disable)",
    "Skill(oo-ratchet:enable)",
)
"""``ask`` rules no scope is to hold; removed where the record says they are ours."""
_INDENT = re.compile(r"\n([ \t]+)")


class SettingsError(ValueError):
    """A settings file is not a document the rules can be put in."""


@dataclass(frozen=True, slots=True)
class Grant:
    """What ``enable`` added: the rules, and the containers it had to create."""

    allow: tuple[str, ...] = ()
    ask: tuple[str, ...] = ()
    created: tuple[str, ...] = ()
    """The ``file``, ``permissions`` and the lists under it that were not there."""

    def encoded(self) -> bytes:
        """Return the record's bytes."""
        record = {"allow": self.allow, "ask": self.ask, "created": self.created}
        return (json.dumps(record, indent=2) + "\n").encode()

    @classmethod
    def read(cls, data: bytes) -> Self | None:
        """Return the record in ``data``, ``None`` when it is not one."""
        try:
            record: object = json.loads(data)
        except ValueError:
            return None
        if not isinstance(record, dict):
            return None
        fields = cast("dict[str, object]", record)
        allow, ask, created = (
            cls._names(fields.get(name)) for name in (*_LISTS, "created")
        )
        if allow is None or ask is None or created is None:
            return None
        return cls(allow, ask, created)

    @staticmethod
    def _names(value: object) -> tuple[str, ...] | None:
        """Return the list ``value`` as strings, ``None`` when it is no list."""
        if not isinstance(value, list):
            return None
        return tuple(str(item) for item in cast("list[object]", value))

    @property
    def retired(self) -> tuple[str, ...]:
        """Return the recorded ``ask`` rules that are retired."""
        return tuple(rule for rule in self.ask if rule in _RETIRED_ASK)

    def current(self) -> Grant:
        """Return this record without the retired rules."""
        ask = tuple(rule for rule in self.ask if rule not in _RETIRED_ASK)
        return Grant(self.allow, ask, self.created)

    def plus(self, added: Grant) -> Grant:
        """Return this record with what ``added`` holds too."""
        return Grant(
            tuple(dict.fromkeys((*self.allow, *added.allow))),
            tuple(dict.fromkeys((*self.ask, *added.ask))),
            tuple(dict.fromkeys((*self.created, *added.created))),
        )


class SettingsDocument:
    """One settings file's bytes, ``None`` when there is no file.

    A change keeps every other key, its order and its value, and the file's
    indentation. A change that would add or remove nothing returns the bytes
    as they were.
    """

    _text: bytes | None

    def __new__(cls, text: bytes | None) -> Self:
        """Read the settings ``text``."""
        self = super().__new__(cls)
        self._text = text
        return self

    def granted(self, before: Grant) -> tuple[bytes, Grant]:
        """Return the file holding every rule, and the record of what is ours.

        The record is ``before`` plus what was added. Each missing rule goes
        before the first one that sorts after it. A retired rule ``before``
        records leaves the file and the record.

        Raises:
            SettingsError: the file does not parse, or a part has the wrong type.
        """
        document = self._document()
        absent = self._absent(document)
        permissions = self._permissions(document)
        dropped = self._drop(permissions, "ask", before.retired, created=False)
        allow, ask = (self._fill(permissions, name) for name in _LISTS)
        if not (allow or ask or dropped) and self._text is not None:
            return self._text, before.current()
        document["permissions"] = permissions
        record = before.current().plus(Grant(allow, ask, absent))
        return self._encoded(document), record

    def retired(self, before: Grant) -> tuple[bytes | None, Grant]:
        """Return the file without ``before``'s retired rules, and the record left.

        Nothing is added. A container ``enable`` created goes when nothing is
        left in it, as in ``withdrawn``, and the record stops claiming it.

        Raises:
            SettingsError: the file does not parse, or a part has the wrong type.
        """
        text = self.withdrawn(Grant(ask=before.retired, created=before.created))
        left = SettingsDocument(text)
        gone = left._absent(left._document())
        created = tuple(name for name in before.created if name not in gone)
        return text, replace(before.current(), created=created)

    def _absent(self, document: dict[str, object]) -> tuple[str, ...]:
        """Return which of the file and its containers are not there yet."""
        permissions = self._permissions(document)
        there = {
            "file": self._text is not None,
            "permissions": "permissions" in document,
            **{name: name in permissions for name in _LISTS},
        }
        return tuple(name for name, found in there.items() if not found)

    def _fill(self, permissions: dict[str, object], name: str) -> tuple[str, ...]:
        """Put every missing rule in the list ``name``; return the rules added."""
        rules = self._rules(permissions, name)
        added = tuple(rule for rule in _RULES[name] if rule not in rules)
        for rule in added:
            after = (i for i, held in enumerate(rules) if self._sorts_after(held, rule))
            at = next(after, len(rules))
            rules.insert(at, rule)
        permissions[name] = rules
        return added

    @staticmethod
    def _sorts_after(held: object, rule: str) -> bool:
        """Return whether the entry ``held`` is a rule that goes after ``rule``."""
        return isinstance(held, str) and held > rule

    def withdrawn(self, grant: Grant) -> bytes | None:
        """Return the file without the rules ``grant`` records.

        A container ``enable`` created goes when nothing is left in it, the file
        included: ``None`` then.

        Raises:
            SettingsError: the file does not parse, or a part has the wrong type.
        """
        if self._text is None:
            return None
        document = self._document()
        permissions = self._permissions(document)
        dropped = [
            self._drop(permissions, name, ours, created=name in grant.created)
            for name, ours in (("allow", grant.allow), ("ask", grant.ask))
        ]
        if not any(dropped):
            return self._text
        if not permissions and "permissions" in grant.created:
            del document["permissions"]
        if not document and "file" in grant.created:
            return None
        return self._encoded(document)

    def _drop(
        self,
        permissions: dict[str, object],
        name: str,
        ours: tuple[str, ...],
        *,
        created: bool,
    ) -> bool:
        """Take ``ours`` out of the list ``name``; return whether it changed.

        A list ``enable`` ``created`` goes when nothing is left in it.
        """
        rules = self._rules(permissions, name)
        kept = [rule for rule in rules if rule not in ours]
        if len(kept) == len(rules):
            return False
        permissions[name] = kept
        if created and not kept:
            del permissions[name]
        return True

    def _document(self) -> dict[str, object]:
        if self._text is None:
            return {}
        try:
            document: object = json.loads(
                self._text, object_pairs_hook=self._unrepeated
            )
        except ValueError as exc:
            msg = f"is not valid JSON: {exc}"
            raise SettingsError(msg) from exc
        if not isinstance(document, dict):
            msg = "does not hold a JSON object"
            raise SettingsError(msg)
        return cast("dict[str, object]", document)

    @staticmethod
    def _unrepeated(pairs: list[tuple[str, object]]) -> dict[str, object]:
        """Return the object of ``pairs``; a repeated key would lose a value."""
        found: dict[str, object] = {}
        for key, value in pairs:
            if key in found:
                msg = f"the key {key!r} appears twice"
                raise ValueError(msg)
            found[key] = value
        return found

    @staticmethod
    def _permissions(document: dict[str, object]) -> dict[str, object]:
        permissions = document.get("permissions", {})
        if not isinstance(permissions, dict):
            msg = "holds a permissions that is not an object"
            raise SettingsError(msg)
        return cast("dict[str, object]", permissions)

    @staticmethod
    def _rules(permissions: dict[str, object], name: str) -> list[object]:
        """Return a copy of the list ``name``, each entry as it is."""
        rules = permissions.get(name, [])
        if not isinstance(rules, list):
            msg = f"holds a permissions.{name} that is not a list"
            raise SettingsError(msg)
        return list(cast("list[object]", rules))

    def _encoded(self, document: dict[str, object]) -> bytes:
        text = (self._text or b"").decode("utf-8", errors="replace")
        indent = _INDENT.search(text)
        out = json.dumps(
            document, indent=indent[1] if indent else 2, ensure_ascii=False
        )
        if text[-1:] in ("", "\n"):  # a new file, or one that ends its last line
            out += "\n"
        if "\r\n" in text:
            out = out.replace("\n", "\r\n")
        try:
            return out.encode()
        except UnicodeEncodeError as exc:
            msg = "holds a lone surrogate, which is not valid text"
            raise SettingsError(msg) from exc
