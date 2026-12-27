"""The OO gate's metrics: one ``Metric`` per name, with target and direction.

A metric's operator (``>=``, ``<=``, ``==``) defines its absolute target.
``Metric`` ranks values by badness, where lower is better: the value for
``<=``, its negation for ``>=``, and the distance to the target for ``==``.

A ceiling metric is bad only above its target, so it is ranked by
``max(value, target)``: under the ceiling every value ranks the same, so
growing a small module is neither a regression nor shrinking it an
improvement; over the ceiling, smaller is better. Module size is a ceiling:
comparing it file by file would reward splitting cohesive code into many tiny
modules. The longest signature is a ceiling too: at or under 5 parameters a
function that gains or loses one is no defect, and a mean would hide one
signature of 16 behind twenty of none. Complexity excess, the complexity a
module's functions hold above 5 each, is counted for each 100 code lines and
is a ceiling at 5: one function at the limit of 10 in a module of 100 lines
or fewer, four of them in a module of 400. A fixed allowance failed half the
modules over 300 lines while the size target allows 400. It is a sum and not
a mean of functions, so a trivial function added or removed moves it only by
the lines it adds. The most complex function is a ceiling as well: a method
moved onto the class that owns its data can take a file from 1 to 2, and at
or under 10 that is no defect.
"""

from __future__ import annotations

from oo_ratchet.core.domain.metrics import MetricSet

OO_METRICS = MetricSet.from_table(
    {
        "encapsulation_ratio": (">=", 1.0),
        "max_params": ("<=", 5),
        "max_complexity": ("<=", 10),
        "complexity_excess": ("<=", 5),
        "module_size": ("<=", 400),
        "init_violations": ("==", 0),
        "public_attr_violations": ("==", 0),
        "future_annotations": ("==", 1),
    },
    ceilings=("module_size", "max_params", "complexity_excess", "max_complexity"),
)
