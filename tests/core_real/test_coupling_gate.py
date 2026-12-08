"""The coupling gate on the shared core behaves as the gate it replaced did.

Every scenario in ``coupling_scenarios`` is played against a real git
repository through ``oo-ratchet coupling <verb>``. The transcript (exit codes,
report lines, usage and input error lines, baseline text, audit lines) must
equal the one in ``golden_coupling_gate.json``.

When the command line moved to ``oo-ratchet <noun> <verb>``, every recorded
step kept its exit code and its state files. What changed: each step's argv
names its verb; a usage error returns 2 instead of raising ``SystemExit(2)``;
its message, and an incomplete scan's, is the ``err`` line on stderr; a
``--json`` state error is one ``{"error": ...}`` object; and the advice in a
report names the verbs (``coupling rebaseline``) instead of the old flags.

The golden file was recorded by playing the same scenarios through the
coupling CLI as it was before it moved onto the core. During the move both
implementations ran side by side and every transcript was equal, except the
wording of a state error (``run_state_error`` steps), which the core words
once for every gate.

Two transcripts, ``bless_within_cap`` and
``bless_a_renamed_file_drops_the_old_row``, differ from that recording: an
import count rising under a cap the base already grants, under either name of a
renamed file, needs no waiver (PL-1900), so their audit rows list the rise
under ``within_limit`` and ``--check`` reports ``PASS``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from oo_ratchet.__main__ import main
from tests.core_real.coupling_play import Play
from tests.core_real.coupling_scenarios import SCENARIOS

pytestmark = pytest.mark.slow

GOLDEN: dict[str, list[dict[str, Any]]] = json.loads(
    (Path(__file__).parent / "golden_coupling_gate.json").read_text()
)


def test_every_scenario_has_a_recorded_transcript() -> None:
    assert sorted(GOLDEN) == sorted(SCENARIOS)


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_gate_transcript_matches_the_recorded_one(
    name: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    play = Play(tmp_path, main, capsys, monkeypatch)
    SCENARIOS[name](play)
    assert play.steps, "a scenario must record at least one run"
    assert json.loads(json.dumps(play.steps)) == GOLDEN[name]
