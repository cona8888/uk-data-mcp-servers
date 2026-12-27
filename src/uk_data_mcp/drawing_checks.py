"""Pair review positions on one sheet without promoting a value to a property.

The normal reader can emit pairs with a measured feature or no feature.
The bridge check only supplies unassigned figures. Keep both unaltered.
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal


def _box(value):
    return (
        isinstance(value, (list, tuple))
        and len(value) == 4
        and all(type(v) is int for v in value)
        and 0 <= value[0] < value[2] <= 1000
        and 0 <= value[1] < value[3] <= 1000
    )


def _overlaps(a, b):
    if not _box(a) or not _box(b):
        return False
    for start, end in ((0, 2), (1, 3)):
        common = min(a[end], b[end]) - max(a[start], b[start])
        if 2 * common < max(a[end] - a[start], b[end] - b[start]):
            return False
    return True


def _millimetres(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,12})?", value):
        amount = Decimal(value)
        if amount > 0:
            return amount
    raise ValueError("Invalid millimetre reading.")


def paired_figures(standard, bridge):
    """Return zero-based review links for unique overlaps on the same page.

    Half of each axis of *both* boxes must overlap. Two matching values do
    not imply successful verification. Missing or ambiguous boxes give no
    link. A link never supplies the label or unit of another reading.
    """
    fingerprint = standard.get("sha256")
    if (
        not isinstance(fingerprint, str)
        or not re.fullmatch("[a-f0-9]{64}", fingerprint)
        or bridge.get("sha256") != fingerprint
        or bridge.get("page", 1) != 1
    ):
        raise ValueError("Cannot compare different working sheets.")
    primary = standard["dimensions"]
    extra = bridge["dimensions"]
    if len(primary) > 40 or len(extra) > 28:
        raise ValueError("Too many readings for a single comparison.")
    matches = [
        [
            j
            for j, other in enumerate(primary)
            if other.get("page", 1) == 1 and _overlaps(item.get("bbox"), other.get("bbox"))
        ]
        for item in extra
    ]
    uses = Counter(j for options in matches for j in options)
    pairs = []
    for i, options in enumerate(matches):
        if len(options) != 1 or uses[options[0]] != 1:
            continue
        j = options[0]
        a = _millimetres(primary[j]["value_mm"])
        b = _millimetres(extra[i]["value_mm"])
        pairs.append({"standard": j, "bridge": i, "disagree": a != b})
    return pairs
