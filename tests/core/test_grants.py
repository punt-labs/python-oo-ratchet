"""The permission rules ``enable`` adds to a settings file and ``disable`` takes out."""

from __future__ import annotations

import json
from typing import cast

import pytest

from oo_ratchet.core.application.grants import Grant, SettingsDocument, SettingsError

ALLOW = ["Bash(oo-ratchet:*)", "Skill(oo-ratchet:*)"]
MINE = b"""{
    "model": "x",
    "permissions": {
        "deny": ["Read(.env)"],
        "allow": [
            "Bash(ls:*)",
            "Skill(oo-ratchet:*)"
        ]
    },
    "env": {"B": "2", "A": "1"}
}
"""


def _permissions(text: bytes) -> dict[str, list[str]]:
    return cast("dict[str, list[str]]", json.loads(text)["permissions"])


def test_only_the_missing_rules_are_added_and_recorded() -> None:
    text, grant = SettingsDocument(MINE).granted(Grant())
    assert _permissions(text)["allow"] == [
        "Bash(ls:*)",
        "Bash(oo-ratchet:*)",
        "Skill(oo-ratchet:*)",
    ]
    assert grant.allow == ("Bash(oo-ratchet:*)",)
    assert "Skill(oo-ratchet:enable)" in grant.ask
    data = json.loads(text)
    assert list(data) == ["model", "permissions", "env"]
    assert list(data["env"]) == ["B", "A"]
    assert text.startswith(b'{\n    "model"')


def test_withdrawing_keeps_the_rule_a_person_had() -> None:
    text, grant = SettingsDocument(MINE).granted(Grant())
    left = SettingsDocument(text).withdrawn(grant)
    assert left is not None
    assert json.loads(left) == json.loads(MINE)
    assert _permissions(left)["allow"] == ["Bash(ls:*)", "Skill(oo-ratchet:*)"]


def test_withdrawing_from_a_file_it_created_leaves_no_file() -> None:
    text, grant = SettingsDocument(None).granted(Grant())
    assert _permissions(text)["allow"] == ALLOW
    assert SettingsDocument(text).withdrawn(grant) is None


def test_a_second_grant_changes_nothing() -> None:
    text, grant = SettingsDocument(MINE).granted(Grant())
    assert SettingsDocument(text).granted(grant) == (text, grant)


def test_the_record_round_trips() -> None:
    _, grant = SettingsDocument(None).granted(Grant())
    assert Grant.read(grant.encoded()) == grant


@pytest.mark.parametrize("record", [b"", b"[]", b'{"allow": 1}', b"\xff"])
def test_an_unreadable_record_is_none(record: bytes) -> None:
    assert Grant.read(record) is None


@pytest.mark.parametrize(
    "text",
    [
        b"{",
        b"[]",
        b'{"permissions": []}',
        b'{"permissions": {"allow": {}}}',
        b"\xff",
    ],
)
def test_a_settings_file_that_cannot_be_read_is_an_error(text: bytes) -> None:
    with pytest.raises(SettingsError):
        SettingsDocument(text).granted(Grant())


@pytest.mark.parametrize(
    "text",
    [
        b'{"permissions": {"deny": ["Read(.env)"]}, "permissions": {}}',
        b'{"env": {"A": "1", "A": "2"}}',
        b'{"model": "\\ud800"}',
    ],
)
def test_a_duplicate_key_or_lone_surrogate_is_an_error(text: bytes) -> None:
    with pytest.raises(SettingsError):
        SettingsDocument(text).granted(Grant())


def test_the_line_endings_are_kept() -> None:
    mine = MINE.replace(b"\n", b"\r\n")
    text, grant = SettingsDocument(mine).granted(Grant())
    assert text.count(b"\r\n") == text.count(b"\n")
    left = SettingsDocument(text).withdrawn(grant)
    assert left is not None
    assert left.count(b"\r\n") == left.count(b"\n") > 0


def test_entries_that_are_not_strings_are_left_as_they_were() -> None:
    mine = b'{"permissions": {"allow": [1, true, {"a": 1}, null], "ask": [2.5]}}'
    text, grant = SettingsDocument(mine).granted(Grant())
    assert json.loads(text)["permissions"]["allow"][:4] == [1, True, {"a": 1}, None]
    left = SettingsDocument(text).withdrawn(grant)
    assert left is not None
    assert json.loads(left) == json.loads(mine)
