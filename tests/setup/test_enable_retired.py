"""Neither ``enable`` nor ``disable`` prompts for turning oo-ratchet on or off."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main
from oo_ratchet.core.adapters.checkout import Checkout

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import GitSandbox

pytestmark = pytest.mark.slow

RETIRED = [
    "Bash(oo-ratchet disable:*)",
    "Bash(oo-ratchet enable:*)",
    "Skill(oo-ratchet:disable)",
    "Skill(oo-ratchet:enable)",
]
KEPT = [
    "Bash(oo-ratchet install:*)",
    "Bash(oo-ratchet uninstall:*)",
    "Skill(oo-ratchet:setup)",
]
UNRELATED = "Bash(git push:*)"
LOCAL = (".claude/settings.local.json", ".punt-labs/local/oo-ratchet/granted.json")
PROJECT = (".claude/settings.json", ".punt-labs/oo-ratchet/granted.json")


@pytest.fixture
def root(git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a fresh repository, made the working directory."""
    monkeypatch.chdir(git_sandbox.root)
    return git_sandbox.root


def _ask(root: Path, path: str) -> list[str]:
    held: list[str] = json.loads((root / path).read_text())["permissions"]["ask"]
    return held


def _as_before(root: Path, settings: str, record: str, *, ours: bool = True) -> None:
    """Put the retired rules in ``settings``, recorded as added when ``ours``."""
    document = json.loads((root / settings).read_text())
    ask = document["permissions"]["ask"]
    document["permissions"]["ask"] = sorted({*ask, *RETIRED, UNRELATED})
    (root / settings).write_text(json.dumps(document, indent=2) + "\n")
    if ours:
        held = json.loads((root / record).read_text())
        held["ask"] = sorted({*held["ask"], *RETIRED})
        (root / record).write_text(json.dumps(held, indent=2) + "\n")


@pytest.mark.parametrize("scope", ["local", "project"])
def test_enable_asks_only_for_what_installs(root: Path, scope: str) -> None:
    settings = LOCAL[0] if scope == "local" else PROJECT[0]
    assert main(["enable", "--scope", scope]) == 0
    assert _ask(root, settings) == KEPT


@pytest.mark.parametrize(("scope", "files"), [("local", LOCAL), ("project", PROJECT)])
def test_enable_removes_the_retired_rules_it_had_added(
    root: Path, scope: str, files: tuple[str, str]
) -> None:
    assert main(["enable", "--scope", scope]) == 0
    _as_before(root, *files)
    assert main(["enable", "--scope", scope]) == 0
    assert _ask(root, files[0]) == sorted([*KEPT, UNRELATED])
    assert json.loads((root / files[1]).read_text())["ask"] == KEPT


def test_disable_removes_the_retired_rules_it_had_added(root: Path) -> None:
    assert main(["enable"]) == 0
    _as_before(root, *LOCAL)
    assert main(["disable"]) == 0
    assert _ask(root, LOCAL[0]) == [UNRELATED]


def test_enable_keeps_a_retired_rule_a_person_had(root: Path) -> None:
    assert main(["enable"]) == 0
    _as_before(root, *LOCAL, ours=False)
    before = (root / LOCAL[0]).read_bytes()
    assert main(["enable"]) == 0
    assert (root / LOCAL[0]).read_bytes() == before


@pytest.mark.parametrize("record", [None, "nonsense"])
def test_enable_without_a_record_keeps_the_retired_rules(
    root: Path, record: str | None
) -> None:
    assert main(["enable"]) == 0
    _as_before(root, *LOCAL)
    (root / LOCAL[1]).unlink()
    if record:
        (root / LOCAL[1]).write_text(record)
    before = (root / LOCAL[0]).read_bytes()
    assert main(["enable"]) == 0
    assert (root / LOCAL[0]).read_bytes() == before


def test_a_personal_enable_under_the_project_removes_only_its_own(root: Path) -> None:
    assert main(["enable"]) == 0
    _as_before(root, *LOCAL)
    assert main(["enable", "--scope", "project"]) == 0
    _as_before(root, *PROJECT)
    shared = (root / PROJECT[0]).read_bytes()
    record = (root / PROJECT[1]).read_bytes()
    document = json.loads((root / LOCAL[0]).read_text())
    document["permissions"]["ask"].remove(KEPT[0])  # a personal run grants nothing
    (root / LOCAL[0]).write_text(json.dumps(document))
    assert main(["enable"]) == 0
    assert _ask(root, LOCAL[0]) == sorted([*KEPT[1:], UNRELATED])
    assert json.loads((root / LOCAL[1]).read_text())["ask"] == KEPT
    assert (root / PROJECT[0]).read_bytes() == shared
    assert (root / PROJECT[1]).read_bytes() == record


def test_a_failed_settings_write_leaves_the_record_claiming_the_rules(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["enable"]) == 0
    _as_before(root, *LOCAL)
    put = Checkout.put

    def failing(files: Checkout, path: str, data: bytes | None) -> None:
        if path == LOCAL[0]:
            raise OSError("disk full")
        put(files, path, data)

    with monkeypatch.context() as patch:
        patch.setattr(Checkout, "put", failing)
        assert main(["enable"]) == 2
    assert main(["enable"]) == 0
    assert _ask(root, LOCAL[0]) == sorted([*KEPT, UNRELATED])


def test_a_failed_write_that_also_adds_a_rule_can_still_be_retried(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["enable"]) == 0
    _as_before(root, *LOCAL)
    for path in LOCAL:  # an earlier version that did not have this rule yet
        document = json.loads((root / path).read_text())
        document.get("permissions", document)["ask"].remove(KEPT[0])
        (root / path).write_text(json.dumps(document))
    put = Checkout.put

    def failing(files: Checkout, path: str, data: bytes | None) -> None:
        if path == LOCAL[0]:
            raise OSError("disk full")
        put(files, path, data)

    with monkeypatch.context() as patch:
        patch.setattr(Checkout, "put", failing)
        assert main(["enable"]) == 2
    assert main(["enable"]) == 0
    assert _ask(root, LOCAL[0]) == sorted([*KEPT, UNRELATED])
    assert sorted(json.loads((root / LOCAL[1]).read_text())["ask"]) == KEPT


def test_retiring_keeps_a_link_whose_target_is_missing(root: Path) -> None:
    assert main(["enable"]) == 0
    _as_before(root, *LOCAL)
    assert main(["enable", "--scope", "project"]) == 0
    settings = root / LOCAL[0]
    settings.unlink()
    settings.symlink_to(root / ".claude" / "elsewhere.json")
    assert main(["enable"]) == 0
    assert settings.is_symlink()


def test_disable_keeps_a_list_a_person_made_after_retiring_emptied_ours(
    root: Path,
) -> None:
    assert main(["enable"]) == 0
    _as_before(root, *LOCAL)
    settings, record = (root / path for path in LOCAL)
    for path in (settings, record):  # only the retired rules are left
        document = json.loads(path.read_text())
        document.get("permissions", document)["ask"] = RETIRED
        path.write_text(json.dumps(document))
    assert main(["enable", "--scope", "project"]) == 0
    assert main(["enable"]) == 0
    document = json.loads(settings.read_text())
    assert "ask" not in document["permissions"]
    document["permissions"]["ask"] = []
    settings.write_text(json.dumps(document))
    assert main(["disable", "--scope", "project"]) == 0
    assert main(["enable"]) == 0
    assert main(["disable"]) == 0
    assert json.loads(settings.read_text())["permissions"]["ask"] == []
