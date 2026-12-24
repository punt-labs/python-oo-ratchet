"""0.2.2: "any" is a superset of the default LCOM exemptions; bless audits gains."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.oo.test_oo_ratchet import GOOD, WORSE
from tests.oo.test_oo_ratchet import GitFixture as OoFixture

from .test_coupling_config import _HEADER, _frozen, _hub, _max_lcom
from .test_coupling_ratchet import AUDIT, GitFixture

pytestmark = pytest.mark.slow

_MARKER_MIXIN = (
    f"{_HEADER}class EventHandlerHost:\n"
    "    __slots__ = ()\n\n"
    "    def on(self, kind: str, handler: object) -> None:\n"
    "        self._handlers.setdefault(kind, []).append(handler)\n\n"
    "    def clear(self) -> None:\n"
    "        self._other.clear()\n"
)


@pytest.mark.parametrize("mode", ["dataclass", "any"])
def test_marker_mixin_mutating_host_state_is_exempt(mode: str) -> None:
    assert _max_lcom(_MARKER_MIXIN, mode) == 0.0


@pytest.mark.parametrize("mode", ["dataclass", "any"])
@pytest.mark.parametrize(
    "write",
    [
        'setattr(self, "_{n}", 1)',
        'self.__setattr__("_{n}", 1)',
        'super().__setattr__("_{n}", 1)',
        'self.__dict__["_{n}"] = 1',
        "self.__dict__.update(_{n}=1)",
    ],
)
def test_dataclass_storing_state_indirectly_is_measured(write: str, mode: str) -> None:
    source = _frozen(write).replace("class Frozen:", "@dataclass\nclass Frozen:")
    assert _max_lcom(source, mode) > 0.0


def _last(path: Path) -> dict[str, object]:
    return dict(json.loads(path.read_text().splitlines()[-1]))


def test_oo_rebaseline_files_audits_improvements(tmp_path: Path) -> None:
    fx = OoFixture(tmp_path)
    fx.write("sub/w.py", WORSE)
    fx.snapshot("sub")
    fx.commit("base")
    fx.write("sub/w.py", GOOD)
    outcome = fx.writer().rebaseline_files(
        fx.scorer(), ["sub/w.py"], reason="r", allow_ci_write=True, source=None
    )
    assert outcome.exit_code == 0
    entry = _last(fx.root / ".punt-labs/oo-ratchet/oo-audit.jsonl")
    assert entry["deltas"] == {}
    assert entry["improved"] == {
        "sub/w.py": {"max_complexity": [12.0, 1.0], "complexity_excess": [7.0, 0.0]}
    }


def test_coupling_rebaseline_files_audits_improvements(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fx = GitFixture(tmp_path, capsys, monkeypatch)
    _hub(fx, 12)
    fx.snapshot()
    fx.commit("base")
    _hub(fx, 11)
    outcome = fx.writer().bless(["pkg/hub.py"])
    assert outcome.exit_code == 0
    entry = _last(fx.root / AUDIT)
    assert entry["deltas"] == {}
    assert entry["improved"] == {"pkg/hub.py": {"efferent_coupling": [12.0, 11.0]}}
    assert entry["files_improved"] == 1


def test_coupling_rebaseline_records_deltas_and_reason(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fx = GitFixture(tmp_path, capsys, monkeypatch)
    _hub(fx, 11)
    fx.snapshot()
    _hub(fx, 12)
    outcome = fx.writer().rebaseline(
        allow_ci_write=True, source="PL-1", reason="counter change"
    )
    assert outcome.exit_code == 0
    entry = _last(fx.root / AUDIT)
    assert entry["reason"] == "counter change"
    deltas = entry["deltas"]
    assert isinstance(deltas, dict)
    assert deltas["pkg/hub.py"]["efferent_coupling"] == [11.0, 12.0]
    assert (entry["files_improved"], entry["files_regressed"]) == (0, 1)


def test_coupling_rebaseline_counts_improved_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fx = GitFixture(tmp_path, capsys, monkeypatch)
    _hub(fx, 12)
    fx.snapshot()
    _hub(fx, 11)
    fx.writer().rebaseline(allow_ci_write=True, source=None, reason="r")
    entry = _last(fx.root / AUDIT)
    assert (entry["files_improved"], entry["files_regressed"]) == (1, 0)
