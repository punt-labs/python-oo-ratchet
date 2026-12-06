"""``make check-docstrings`` applies the standard's pydoclint rules."""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import pytest

from tests import docstring_gate


def _check(tmp_path: Path, source: str) -> int:
    (tmp_path / "mod.py").write_text(textwrap.dedent(source), encoding="utf-8")
    return docstring_gate.main([str(tmp_path)])


def _stub(program: str) -> tuple[str, ...]:
    return (sys.executable, "-c", program)


def test_a_partial_args_section_passes(tmp_path: Path) -> None:
    source = '''
    def f(a: int, b: int) -> int:
        """Add.

        Args:
            a: The first.

        Returns:
            The sum.
        """
        return a + b
    '''
    assert _check(tmp_path, source) == 0


def test_an_omitted_args_section_and_return_description_pass(tmp_path: Path) -> None:
    source = '''
    def f(a: int, b: int) -> int:
        """Add the two."""
        return a + b
    '''
    assert _check(tmp_path, source) == 0


def test_a_renamed_argument_leaves_a_stale_entry_that_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = '''
    def f(a: int, b: int) -> int:
        """Add.

        Args:
            a: The first.
            c: The old name of the second.

        Returns:
            The sum.
        """
        return a + b
    '''
    assert _check(tmp_path, source) == 1
    assert "DOC103" in capsys.readouterr().out


def test_a_surplus_entry_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = '''
    def f(a: int) -> None:
        """Do.

        Args:
            a: One.
            b: Two.
        """
    '''
    assert _check(tmp_path, source) == 1
    assert "DOC102" in capsys.readouterr().out


def test_a_stale_argument_in_a_new_constructor_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = '''
    class Thing:
        """A thing."""

        def __new__(cls, size: int) -> Thing:
            """Build it.

            Args:
                width: The old name of size.

            Returns:
                The new thing.
            """
            return object.__new__(cls)
    '''
    assert _check(tmp_path, source) == 1
    assert "DOC103" in capsys.readouterr().out


def test_a_non_google_section_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = '''
    def f(a: int) -> int:
        """Do.

        Parameters
        ----------
        a : int
            One.

        Returns
        -------
        int
            Two.
        """
        return a
    '''
    assert _check(tmp_path, source) == 1
    assert "DOC003" in capsys.readouterr().out


def test_types_in_the_docstring_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = '''
    def f(a: int) -> None:
        """Do.

        Args:
            a (int): One.
        """
    '''
    assert _check(tmp_path, source) == 1
    assert "DOC111" in capsys.readouterr().out


def test_arguments_on_the_class_and_on_init_fail(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = '''
    class Thing:
        """A thing.

        Args:
            a: One.
        """

        def __init__(self, a: int) -> None:
            """Build it.

            Args:
                a: One.
            """
    '''
    assert _check(tmp_path, source) == 1
    assert "DOC304" in capsys.readouterr().out


def test_a_parse_error_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _check(tmp_path, "def f(:\n") == 1
    assert "DOC002" in capsys.readouterr().out


def test_a_missing_path_is_a_tool_failure(tmp_path: Path) -> None:
    assert docstring_gate.main([str(tmp_path / "absent")]) == 2


def test_a_tool_that_exits_with_another_status_is_a_failure() -> None:
    with pytest.raises(docstring_gate.ToolFailureError, match="exited 3"):
        docstring_gate.violations(["x"], _stub("import sys; sys.exit(3)"))


def test_a_tool_that_cannot_start_is_a_failure() -> None:
    with pytest.raises(docstring_gate.ToolFailureError, match="cannot run"):
        docstring_gate.violations(["x"], ("/nonexistent/pydoclint",))


def test_unrecognized_output_is_a_failure() -> None:
    program = "import sys; sys.stderr.write('boom\\n'); sys.exit(1)"
    with pytest.raises(docstring_gate.ToolFailureError, match="unrecognized"):
        docstring_gate.violations(["x"], _stub(program))


def test_findings_with_a_clean_exit_status_are_a_failure() -> None:
    program = "import sys; sys.stderr.write('m.py:1: DOC102: x\\n')"
    with pytest.raises(docstring_gate.ToolFailureError, match="exited 0 with 1"):
        docstring_gate.violations(["x"], _stub(program))


def test_a_failing_exit_status_without_findings_is_a_failure() -> None:
    with pytest.raises(docstring_gate.ToolFailureError, match="exited 1 with 0"):
        docstring_gate.violations(["x"], _stub("import sys; sys.exit(1)"))


def test_only_the_standards_codes_fail() -> None:
    def violation(code: str, text: str) -> docstring_gate.Violation:
        return docstring_gate.Violation("m.py", 1, code, text)

    undocumented = (
        "Arguments in the function signature but not in the docstring: [b: ]."
    )
    stale = "Arguments in the docstring but not in the function signature: [c: ]."
    assert not violation("DOC101", "fewer").fails()
    assert not violation("DOC103", undocumented).fails()
    assert violation("DOC103", f"{undocumented} {stale}").fails()
    assert not violation("DOC201", "no return").fails()
    for code in ("DOC001", "DOC002", "DOC003", "DOC102", "DOC111", "DOC304"):
        assert violation(code, "x").fails(), code
