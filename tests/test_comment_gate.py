"""``make check-comments`` fails on tracker references in comments and docstrings."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests import comment_gate


def _run(tmp_path: Path, source: str, *flags: str) -> int:
    (tmp_path / "mod.py").write_text(source, encoding="utf-8")
    return comment_gate.main([*flags, str(tmp_path)])


def test_clean_input_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = _run(tmp_path, '"""Doc."""\n\n# a plain comment\nX = 1\n')
    assert code == 0
    assert capsys.readouterr().out == ""


def test_a_tracker_reference_in_a_comment_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _run(tmp_path, "X = 1\n# see PL-1234 for why\n")
    assert code == 1
    assert f"{tmp_path / 'mod.py'}:2: tracker reference: 'PL-1234'" in (
        capsys.readouterr().out
    )


def test_a_tracker_reference_in_a_docstring_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = 'def f() -> None:\n    """Do it.\n\n    Tracked in PR #12.\n    """\n'
    code = _run(tmp_path, source)
    assert code == 1
    assert f"{tmp_path / 'mod.py'}:4: tracker reference: 'PR #12'" in (
        capsys.readouterr().out
    )


def test_a_tracker_reference_in_an_ordinary_string_is_not_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = (
        'TEXT = "see PL-1234 and PR #12"\n\n\ndef f() -> str:\n    return "issue #7"\n'
    )
    code = _run(tmp_path, source)
    assert code == 0
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "text",
    [
        "https://linear.app/punt-labs/issue/PL-9/x",
        "https://github.com/punt-labs/lux/issues/4",
        "https://github.com/punt-labs/lux/pull/4",
        "issue #3",
        "pull request #3",
        "vox #3",
        "quarry PR #3",
        "oo-ratchet #3",
    ],
)
def test_every_tracker_pattern_fails(tmp_path: Path, text: str) -> None:
    code = _run(tmp_path, f"# {text}\n")
    assert code == 1


@pytest.mark.parametrize("text", ["plan PL-x", "PL-", "version #3", "the issue is"])
def test_issue_like_tokens_that_are_not_references_pass(
    tmp_path: Path, text: str
) -> None:
    code = _run(tmp_path, f"# {text}\n")
    assert code == 0


def test_a_syntax_error_exits_two(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _run(tmp_path, "def f(:\n")
    assert code == 2
    assert "mod.py" in capsys.readouterr().err


def test_a_tokenizer_error_exits_two(tmp_path: Path) -> None:
    code = _run(tmp_path, "x = (1,\n")
    assert code == 2


def test_a_missing_path_exits_two(tmp_path: Path) -> None:
    assert comment_gate.main([str(tmp_path / "absent")]) == 2


def test_an_undecodable_file_exits_two(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_bytes(b"# \xff\xfe\n")
    assert comment_gate.main([str(tmp_path)]) == 2


def test_a_broken_file_beside_a_tracker_reference_still_exits_two(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.py").write_text("# PL-1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def f(:\n", encoding="utf-8")
    assert comment_gate.main([str(tmp_path)]) == 2


NARRATION = '"""Doc."""\n\n# this no longer lists a module\nX = 1\n'


def test_narration_is_silent_by_default(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _run(tmp_path, NARRATION)
    assert code == 0
    assert capsys.readouterr().out == ""


def test_narration_is_advisory_with_the_flag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = _run(tmp_path, NARRATION, "--narration")
    assert code == 0
    out = capsys.readouterr().out
    assert f"{tmp_path / 'mod.py'}:3: narration (advisory): 'no longer'" in out


def test_narration_in_a_docstring_and_a_tracker_reference_together(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = '"""Formerly PL-5."""\n'
    code = _run(tmp_path, source, "--narration")
    out = capsys.readouterr().out
    assert code == 1
    assert "'PL-5'" in out
    assert "'Formerly'" in out
