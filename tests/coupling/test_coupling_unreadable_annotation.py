"""A quoted annotation Python cannot read does not fail the coupling gate."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from oo_ratchet.__main__ import main

if TYPE_CHECKING:
    from tests.conftest import GitSandbox

# A class that holds a bundle is what makes the gate read return annotations.
_MODULE = """\
class Pair:
    x: int
    y: int


class Holder:
    pair: Pair

    def a(self):
        return self.pair.x

    def b(self):
        return self.pair.y


def make() -> {0}:
    return Pair()
"""


@pytest.mark.parametrize(
    "annotation",
    [r'"\ud800"', '"' + "-" * 20000 + '1"'],
    ids=["surrogate", "too-deep"],
)
def test_check_reads_past_it(
    git_sandbox: GitSandbox, monkeypatch: pytest.MonkeyPatch, annotation: str
) -> None:
    monkeypatch.chdir(git_sandbox.root)
    git_sandbox.write("src/pkg/model.py", _MODULE.format("Pair"))
    seat = ["coupling", "rebaseline", "src/pkg", "--reason", "seat"]
    assert main([*seat, "--allow-ci-write"]) == 0
    base = git_sandbox.commit("base")
    git_sandbox.write("src/pkg/model.py", _MODULE.format(annotation))
    check = ["coupling", "check", "src/pkg", "--base-ref", base, "--require-base"]
    assert main(check) == 0
