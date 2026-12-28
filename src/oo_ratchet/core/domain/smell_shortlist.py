"""Every place the advisor is asked to judge for a smell, from all three shortlists."""

from __future__ import annotations

from .alternative_classes import alternative_classes
from .explaining_comments import explaining_comments
from .modules import ModuleIndex
from .mysterious_names import mysterious_names
from .smell_candidate import Candidate, interleaved


def shortlist(index: ModuleIndex) -> tuple[Candidate, ...]:
    """Return the candidates of each smell in turn, clearest first within each."""
    modules = index.modules()
    return interleaved(
        mysterious_names(modules),
        explaining_comments(modules),
        alternative_classes(index),
    )
