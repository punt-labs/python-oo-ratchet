"""The loop-pipeline rule: a ``for`` loop that only builds one value."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from tests.design_runs import design_json


def scan(tmp_path: Path, source: str) -> list[dict[str, object]]:
    """Return the loop-pipeline rows for a package whose one module is ``source``."""
    root = tmp_path / "pkg"
    root.mkdir()
    (root / "model.py").write_text(textwrap.dedent(source))
    doc = json.loads(design_json(root))
    return [row for row in doc["findings"] if row["rule"] == "loop-pipeline"]


def function(body: str) -> str:
    return "def build(items, other):\n" + textwrap.indent(textwrap.dedent(body), "    ")


@pytest.mark.parametrize(
    "body",
    [
        "out = []\nfor i in items:\n    out.append(i.name)\n",
        "out: list[str] = []\nfor i in items:\n    if i:\n        out.append(i)\n",
        "out = list()\nfor i in items:\n    out.append(i)\n",
        "out = set()\nfor i in items:\n    out.add(i)\n",
        "out = {}\nfor k, v in items:\n    out[k] = v\n",
        "out = dict()\nfor i in items:\n    out[i.key] = i\n",
        "total = 0\nfor i in items:\n    total += i.size\n",
        "total = 0.0\nfor i in items:\n    if i.live:\n        total += 1\n",
        "out = []\nlimit = 3\nfor i in items:\n    out.append(i + limit)\n",
    ],
)
def test_a_loop_that_builds_one_value_is_reported(tmp_path: Path, body: str) -> None:
    rows = scan(tmp_path, function(body))
    assert [row["symbol"] for row in rows] == ["build"]


@pytest.mark.parametrize(
    "body",
    [
        # Not built here: the loop adds to something that already exists.
        "for i in items:\n    other.append(i)\n",
        "out = [1]\nfor i in items:\n    out.append(i)\n",
        "out = []\nout.append(0)\nfor i in items:\n    out.append(i)\n",
        "out = []\nfor i in items:\n    self._out.append(i)\n",
        # The value reads what is being built.
        "out = []\nfor i in items:\n    if i not in out:\n        out.append(i)\n",
        "out = {}\nfor i in items:\n    out[i] = len(out)\n",
        "out = []\nfor i in out:\n    out.append(i)\n",
        # More than one thing happens.
        "out = []\nfor i in items:\n    out.append(i)\n    print(i)\n",
        "out = []\nfor i in items:\n    log(i)\n",
        (
            "out = []\nfor i in items:\n    if i:\n        out.append(i)\n    else:\n"
            "        out.append(0)\n"
        ),
        (
            "out = []\nfor i in items:\n    if i:\n        if i.x:\n"
            "            out.append(i)\n"
        ),
        "out = []\nfor i in items:\n    out.append(i)\nelse:\n    print(out)\n",
        "out = []\nfor i in items:\n    for j in i:\n        out.append(j)\n",
        "out = []\nfor i in items:\n    out.append(i)\n    break\n",
        "out = []\nfor i in items:\n    out.append((yield i))\n",
        # Not a comprehension, a sum or a generator.
        "out = {}\nfor i in items:\n    out[i] += 1\n",
        "out = {}\nfor i in items:\n    out[i][0] = 1\n",
        "out = ''\nfor i in items:\n    out += i\n",
        "out = []\nfor i in items:\n    out += i\n",
        "total = 0\nfor i in items:\n    total *= i\n",
        "out = []\nfor i in items:\n    out.extend(i)\n",
    ],
)
def test_the_rule_stays_quiet(tmp_path: Path, body: str) -> None:
    assert scan(tmp_path, function(body)) == []


def test_an_await_in_the_body_keeps_the_rule_quiet(tmp_path: Path) -> None:
    source = (
        "async def build(items):\n    out = []\n    for i in items:\n"
        "        out.append(await i)\n"
    )
    assert scan(tmp_path, source) == []


def test_one_finding_per_function_names_what_the_loops_build(tmp_path: Path) -> None:
    body = (
        "a = []\nfor i in items:\n    a.append(i)\n"
        "b = set()\nfor i in items:\n    b.add(i)\n"
    )
    rows = scan(tmp_path, function(body))
    assert [row["line"] for row in rows] == [3]
    assert "a, b" in str(rows[0]["detail"])
