"""The file and report adapters: formats, stores, config, report rendering."""

from __future__ import annotations

from pathlib import Path

import pytest

from oo_ratchet.core.adapters.formats import (
    AuditFormat,
    decode_baseline,
    encode_baseline,
)
from oo_ratchet.core.adapters.gatecli import GateCli
from oo_ratchet.core.adapters.jsonstore import AuditFile, JsonBaselineStore
from oo_ratchet.core.adapters.pyprojectconfig import pyproject_table
from oo_ratchet.core.adapters.scoredtree import ScoredTree
from oo_ratchet.core.domain.errors import StateError
from oo_ratchet.core.domain.records import AuditRecord
from oo_ratchet.core.domain.scores import Measurement, Score
from oo_ratchet.core.domain.verdicts import (
    Failure,
    FileReview,
    MetricRow,
    Review,
    Verdict,
)


@pytest.mark.parametrize(
    "text",
    ["{", "[]", '{"a.py": "x"}', '{"a.py": {"m": true}}', '{"a.py": {"m": "1"}}'],
)
def test_baseline_format_fails_closed(text: str) -> None:
    with pytest.raises(StateError):
        decode_baseline(text, "t")


def test_baseline_format_round_trips_sorted() -> None:
    text = encode_baseline({"b.py": {"m": 1.0}, "a.py": {"m": 2.0}})
    assert text.index("a.py") < text.index("b.py")
    assert decode_baseline(text, "t") == {"a.py": {"m": 2.0}, "b.py": {"m": 1.0}}


def test_audit_format_round_trips_and_keeps_extras() -> None:
    record = AuditRecord(
        verdict="rebaseline-files",
        deltas={"a.py": {"m": [1.0, 2.0]}},
        files_scored=1,
        reason="why",
        source="s",
        commit="abc",
        extra={"improved": {}},
    )
    (back,) = AuditFormat.decode(AuditFormat.encode(record, "2026-01-01T00:00:00Z"))
    assert back.ts == "2026-01-01T00:00:00Z"
    assert (back.verdict, back.reason, back.extra) == (
        "rebaseline-files",
        "why",
        {"improved": {}},
    )
    assert back.waivers() == record.waivers()


def test_audit_format_names_the_bad_line() -> None:
    with pytest.raises(StateError, match="malformed audit entry"):
        AuditFormat.decode('{"verdict": "x"}\n<<<<<<< conflict\n')


@pytest.mark.parametrize(
    "line",
    [
        '{"verdict":"relaxed","removed":5}',
        '{"verdict":"relaxed","removed":"src/a.py"}',
        '{"verdict":"relaxed","removed":["a.py",3]}',
        '{"verdict":"relaxed","files_scored":"x"}',
        '{"verdict":"relaxed","files_improved":3.5}',
        '{"verdict":"relaxed","files_regressed":true}',
        '{"verdict":"relaxed","reason":7}',
        '{"verdict":"relaxed","commit":["abc"]}',
    ],
)
def test_audit_format_refuses_a_wrong_typed_field(line: str) -> None:
    with pytest.raises(StateError, match="malformed audit entry"):
        AuditFormat.decode(line + "\n")


@pytest.mark.parametrize(
    "line",
    [
        '{"verdict":"relaxed","deltas":{"a.py":{"m":[1,"bad"]}}}',
        '{"verdict":"relaxed","deltas":{"a.py":{"m":[true]}}}',
    ],
)
def test_audit_format_refuses_malformed_delta_values(line: str) -> None:
    """A list with a non-number fails closed: repairing it could mask a waiver."""
    with pytest.raises(StateError, match="malformed audit entry"):
        AuditFormat.decode(line + "\n")


@pytest.mark.parametrize("value", ["true", '"1"', "{}", "null", "3"])
def test_audit_format_drops_a_delta_value_that_is_not_a_list(value: str) -> None:
    """A hand-written marker such as ``{"new": true}`` waives nothing: dropped.

    vox's audit log holds ``"reply_delivery.py": {"new": true}`` (PL-1961); the
    well-formed metrics of the same line are kept.
    """
    line = (
        '{"verdict":"relaxed","deltas":{"a.py":{"m":[1.0,2.0]},'
        '"b.py":{"new":' + value + ',"n":[3.0,4.0]}}}\n'
    )
    (record,) = AuditFormat.decode(line)
    assert record.deltas == {"a.py": {"m": [1.0, 2.0]}, "b.py": {"n": [3.0, 4.0]}}


def test_a_dropped_delta_value_keeps_the_line_distinct() -> None:
    """Identity reads the line as written, so dropping a marker masks nothing.

    A clean waiver with the same remaining deltas as a hand-written base line
    is still new, and the hand-written line still round-trips unchanged.
    """
    marked = (
        '{"verdict":"relaxed","deltas":{"a.py":{"m":[1.0,2.0]},"b.py":{"new":true}}}\n'
    )
    clean = '{"verdict":"relaxed","deltas":{"a.py":{"m":[1.0,2.0]}}}\n'
    (base,) = AuditFormat.decode(marked)
    (head,) = AuditFormat.decode(clean)
    assert base.deltas == {"a.py": {"m": [1.0, 2.0]}}
    assert base.key() != head.key()
    assert AuditRecord.waivers_since((head,), (base,)) != frozenset()
    rewritten = AuditFormat.encode(base, "t")
    assert '"b.py":{"new":true}' in rewritten
    assert AuditFormat.decode(rewritten)[0].deltas == base.deltas


@pytest.mark.parametrize("key", ["deltas", "note"])
def test_a_line_nested_too_deeply_to_compare_is_a_malformed_entry(key: str) -> None:
    """A kept value too deep for the record's identity fails closed, by name."""
    deep = "[" * 5000 + "]" * 5000
    line = '{"verdict":"relaxed","' + key + '":{"a.py":' + deep + "}}\n"
    with pytest.raises(
        StateError, match=r"malformed audit entry.*nested too deeply to compare"
    ):
        AuditFormat.decode(line)


def test_a_line_past_the_parser_depth_limit_is_a_malformed_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The JSON parser's own recursion limit fails closed, by name, too.

    The depth at which ``json.loads`` overflows depends on the runtime's stack
    (100000 levels overflow on macOS and parse on CI's Linux runners), so the
    parser is made to overflow here rather than relying on a fixed depth.
    """

    def overflow(_text: str) -> object:
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr("oo_ratchet.core.adapters.formats.json.loads", overflow)
    with pytest.raises(
        StateError, match=r"malformed audit entry.*nested too deeply to parse"
    ):
        AuditFormat.decode('{"verdict":"relaxed"}\n')


def test_audit_format_reads_an_integer_too_large_for_a_float() -> None:
    big = "1" + "0" * 400
    (record,) = AuditFormat.decode(
        '{"verdict":"relaxed","deltas":{"a.py":{"m":[' + big + "]}}}\n"
    )
    assert record.deltas["a.py"]["m"] == [int(big)]


def test_malformed_base_delta_cannot_mask_a_new_waiver() -> None:
    bad_base = '{"verdict":"relaxed","deltas":{"a.py":{"m":[1,"bad"]}}}'
    with pytest.raises(StateError):
        AuditFormat.decode(bad_base + "\n")
    good = AuditFormat.decode('{"verdict":"relaxed","deltas":{"a.py":{"m":[1]}}}\n')
    assert AuditRecord.waivers_since(good, None) != frozenset()


def test_audit_format_accepts_the_nulls_it_writes() -> None:
    record = AuditRecord(verdict="relaxed", commit=None, source=None, reason=None)
    (back,) = AuditFormat.decode(AuditFormat.encode(record, "2026-01-01T00:00:00Z"))
    assert back.commit is None
    assert back.removed == ()


def test_audit_record_key_ignores_key_order() -> None:
    a = AuditRecord("relaxed", deltas={"a.py": {"m": [1, 2], "n": [3, 4]}})
    b = AuditRecord("relaxed", deltas={"a.py": {"n": [3, 4], "m": [1, 2]}})
    assert a.key() == b.key()


def test_stores_persist_and_stamp(tmp_path: Path) -> None:
    store = JsonBaselineStore(tmp_path / "b.json")
    assert not store.exists()
    assert store.rows() == {}
    store.save({"a.py": {"m": 1.0}})
    assert store.rows() == {"a.py": {"m": 1.0}}
    audit = AuditFile(tmp_path / "a.jsonl")
    assert audit.records() == ()
    audit.append(AuditRecord("pass"))
    assert audit.records()[0].ts is not None


def test_store_rejects_a_corrupt_file(tmp_path: Path) -> None:
    (tmp_path / "b.json").write_text("{")
    with pytest.raises(StateError):
        JsonBaselineStore(tmp_path / "b.json").rows()


def test_pyproject_table(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text('[tool.oo-ratchet.layers]\nentry = ["x"]\n[tool]\nbad = 1\n')
    assert pyproject_table(path, "tool", "oo-ratchet", "layers") == {"entry": ["x"]}
    assert pyproject_table(path, "tool", "ruff") == {}
    with pytest.raises(StateError):
        pyproject_table(path, "tool", "bad")
    assert pyproject_table(tmp_path / "none.toml", "tool") == {}
    path.write_text("[")
    with pytest.raises(StateError):
        pyproject_table(path)


def test_scored_tree_keys_and_existence(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("")
    scan = Measurement((Score("a.py", {"m": 1.0}),))
    tree = ScoredTree(tmp_path, scan, tmp_path, lambda _source, _root: scan)
    assert tree.measure() is scan
    assert tree.exists("a.py")
    assert not tree.exists("b.py")
    assert tree.key("./a.py") == "a.py"
    assert tree.key(str(tmp_path / "a.py")) == "a.py"
    assert tree.key("/elsewhere/x.py") == "/elsewhere/x.py"


def test_gate_cli_text_and_json() -> None:
    row = MetricRow("a.py", "m", "1.000", "2.000", "+1.000", "REGRESSED")
    review = Review((FileReview("a.py", rows=(row,), regressed=("m",)),))
    verdict = Verdict(
        failures=(Failure("regression", ("a.py: m",)), Failure("stale-row", ("a.py",))),
        review=review,
    )
    cli = GateCli("make update-oo")
    text = cli.text(verdict)
    assert any("REGRESSED" in ln for ln in text)
    assert "FAIL: regression detected: a.py: m" in text
    assert "FAIL: baseline out of date -- run make update-oo: a.py" in text
    assert cli.exit_code(verdict) == 1
    assert '"kind": "regression"' in cli.json(verdict)
    assert cli.text(Verdict.ok("fine"))[-1] == "PASS: fine"
    assert cli.exit_code(Verdict.ok()) == 0


def test_ci_write_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    blocked = GateCli.write_blocked(allow_ci_write=False)
    assert blocked is not None
    assert not blocked.passed
    assert GateCli.write_blocked(allow_ci_write=True) is None
    monkeypatch.delenv("GITHUB_ACTIONS")
    assert GateCli.write_blocked(allow_ci_write=False) is None
