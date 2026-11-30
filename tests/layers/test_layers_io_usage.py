"""The layers gate's io edges follow how a domain module uses ``io``."""

from __future__ import annotations

import json
from typing import cast

import pytest

from tests.layers.test_layers_domain_purity_round2 import _fixed, _run
from tests.layers_repo import LayersRepo

FILE_IO = [
    "import io\nf = io.open('x')",
    "from io import *\nf = FileIO('x')",
    "from io import *\nf = open_code('x')",
    "import io\nf = getattr(io, 'open')('x')",
    "import io\nstream = io\nf = stream.open('x')",
    "from io import _io\nf = _io.FileIO('x')",
    "from io import _io\n_io.open('x')",
    "import _io\n_io.open('x')",
    "import io\nf = io.RawIOBase.__subclasses__()",
    "import io\nio.StringIO.__mro__[-2]",
    "from io import BytesIO\nBytesIO.__base__.__base__",
    "import io\ntype(io.StringIO()).__mro__",
    "import io\nio.text_encoding.__self__.open('x')",
    "from io import text_encoding\ntext_encoding.__self__",
    "import io\nglobals()['io'].open('x')",
    "import io\nvars()['io'].open('x')",
    "import io\nlocals()",
    "import io\nlocals()['io'].open('x')",
    "import io\ndef f():\n    import io\n    locals()['io'].open('x')",
    "import io\nio.StringIO.__init__.__self__",
    "import io\nio.StringIO.__class__",
    "import io\ndef f(ns=locals()):\n    return ns['io'].open('x')",
    "import io\nf = lambda ns=vars(): ns['io'].open('x')",
    "import io\ndef reg(ns): ...\n@reg(locals())\ndef f(): pass",
    "import io\ndef f(ns=vars()): ...",
]
MEMORY = [
    "import io\nb = io.StringIO()",
    "import io\nb = io.TextIOWrapper(io.BytesIO(b''))",
    "import io",
    "import io\nclass A:\n def d(self):\n  b = io.StringIO()\n  return vars(self)",
    (
        "import io\nb = io.StringIO()\n"
        "def f(name):\n    return '{name}'.format(**locals())"
    ),
    "import io\nb = io.StringIO()\ndef f():\n    log.debug('s %s', locals())",
    (
        "import io\nclass Buf(io.StringIO):\n"
        "    def __init__(self):\n        io.StringIO.__init__(self)"
    ),
    (
        "from io import StringIO\nclass Buf(StringIO):\n"
        "    def __new__(cls):\n        return StringIO.__new__(cls)"
    ),
]


def _baseline(repo: LayersRepo, source: str) -> dict[str, object]:
    _fixed(repo, "pkg", {"cli": "", "cli2": "", "domain": source, "domain2": ""})
    repo.commit_as_origin_main()
    assert _run(repo, "pkg", "--update")[0] == 0
    return cast("dict[str, object]", json.loads(repo.baseline.read_text()))


@pytest.mark.parametrize("source", FILE_IO)
def test_file_io_through_io_is_an_edge(repo: LayersRepo, source: str) -> None:
    assert "pkg.domain" in _baseline(repo, source)


@pytest.mark.parametrize("source", MEMORY)
def test_in_memory_io_is_not_an_edge(repo: LayersRepo, source: str) -> None:
    assert _baseline(repo, source) == {}
