"""numfmt — strip floating-point noise from numbers before they are written.

    import numfmt
    numfmt.clean(0.1 + 0.2)        # 0.3
    numfmt.clean(1 / 3)            # 0.3333333333333333 (a real value: untouched)
    numfmt.clean_tree(doc)         # the same, through nested dicts and lists

clean(x) is the shortest decimal of 1..12 significant digits within 1e-13 relative of x; -0 becomes 0. Ints, bools,
strings and non-finite floats pass through. Pure, idempotent: the same input always gives the same output.
Idea seen in Graphite (MIT/Apache-2.0).
"""
from __future__ import annotations

import math

REL = 1e-13
MAX_DIGITS = 12


def clean(x):
    """x without float noise: the first of 1..12 significant digits that lands within 1e-13 relative. Pure."""
    if isinstance(x, bool) or not isinstance(x, float) or not math.isfinite(x):
        return x
    if x == 0:
        return 0.0  # also -0.0
    for n in range(1, MAX_DIGITS + 1):
        r = float(f"{x:.{n}g}")
        if abs(r - x) <= REL * abs(x):
            return r
    return x


def clean_tree(obj):
    """clean() applied to every float inside nested dicts, lists and tuples (keys untouched). Pure."""
    if isinstance(obj, dict):
        return {k: clean_tree(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean_tree(v) for v in obj]
    return clean(obj)
