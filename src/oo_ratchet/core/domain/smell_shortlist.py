"""Every place the advisor is asked to judge for a smell, from all three shortlists."""

from __future__ import annotations

from .alternative_classes import alternative_classes
from .explaining_comments import explaining_comments
from .modules import ModuleIndex
from .mysterious_names import mysterious_names
from .smell_candidate import Candidate, Skip, interleaved


def shortlist(index: ModuleIndex, skip: Skip) -> tuple[Candidate, ...]:
    """Return the candidates of each smell in turn, clearest first within each.

    A candidate ``skip`` accepts is left out, and the next one takes its place.
    """
    modules = index.modules()
    return interleaved(
        mysterious_names(modules, skip),
        explaining_comments(modules, skip),
        alternative_classes(index, skip),
    )
