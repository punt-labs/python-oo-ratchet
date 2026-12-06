"""What every advisor prompt says beyond one cause."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field

from .promptdata import clean


@dataclass(frozen=True, slots=True)
class PromptContext:
    """The layer of each module and the paths a step may not name.

    ``rings`` maps a module to its layer name. ``protected`` are the path
    patterns a step may not name; a reply that names one is refused whole.
    """

    rings: Mapping[str, str] = field(default_factory=lambda: dict[str, str]())
    protected: tuple[str, ...] = ()


def protected_rule(protected: tuple[str, ...]) -> list[str]:
    """Return the line that names the paths a step may not name; none if no paths."""
    if not protected:
        return []
    names = json.dumps([clean(p) for p in protected], ensure_ascii=False)
    rule = "Never name these paths in a step, they define the gates and a person "
    rule += f"edits them; a reply that names one is refused whole: {names}"
    return [rule]
