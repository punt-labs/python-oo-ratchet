"""An object bound where others can reach it is not built for one call."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.design_runs import design_json

CONF = (
    "class Conf:\n"
    "    def __init__(self, n): self._n = n\n"
    "    @property\n"
    "    def value(self): return self._n * 2\n"
)
TASK = (
    "class Task:\n"
    "    def __init__(self, n): self._n = n\n"
    "    def run(self): return self._n * 2\n"
)


def hollow(tmp_path: Path, **modules: str) -> list[str]:
    """Return the classes a scan of ``modules`` reports as hollow."""
    root = tmp_path / "pkg"
    root.mkdir()
    for name, text in modules.items():
        (root / f"{name}.py").write_text(text)
    rows: list[dict[str, object]] = json.loads(design_json(root))["findings"]
    return [str(row["symbol"]) for row in rows if row["rule"] == "hollow-class"]


CASES = {
    "property": (CONF + "conf = Conf(1)\nLIMIT = conf.value\n", "conf.value"),
    "method": (TASK + "conf = Task(1)\nLIMIT = conf.run()\n", "conf.run()"),
}


@pytest.mark.parametrize("case", list(CASES))
def test_an_object_another_module_imports_is_not_hollow(
    tmp_path: Path, case: str
) -> None:
    source, use = CASES[case]
    other = f"from .a import conf\n\ndef twice(): return {use}\n"
    assert hollow(tmp_path, a=source, b=other) == []


@pytest.mark.parametrize("case", list(CASES))
def test_an_object_bound_at_module_level_is_not_hollow(
    tmp_path: Path, case: str
) -> None:
    assert hollow(tmp_path, a=CASES[case][0]) == []


@pytest.mark.parametrize("case", list(CASES))
def test_an_object_bound_in_a_class_body_is_not_hollow(
    tmp_path: Path, case: str
) -> None:
    source, _ = CASES[case]
    head, bind, use = source.rsplit("\n", 3)[0], *source.splitlines()[-2:]
    held = f"{head}\nclass Holder:\n    {bind}\n    {use}\n"
    assert hollow(tmp_path, a=held) == []


@pytest.mark.parametrize("case", list(CASES))
def test_an_object_bound_to_a_global_is_not_hollow(tmp_path: Path, case: str) -> None:
    source, use = CASES[case]
    head, bind = source.rsplit("\n", 3)[0], source.splitlines()[-2]
    function = f"def load():\n    global conf\n    {bind}\n    return {use}\n"
    assert hollow(tmp_path, a=f"{head}\n{function}") == []


@pytest.mark.parametrize("case", list(CASES))
def test_an_object_bound_inside_a_function_is_still_hollow(
    tmp_path: Path, case: str
) -> None:
    source, use = CASES[case]
    head, bind = source.rsplit("\n", 3)[0], source.splitlines()[-2]
    function = f"def load():\n    {bind}\n    return {use}\n"
    assert len(hollow(tmp_path, a=f"{head}\n{function}")) == 1
