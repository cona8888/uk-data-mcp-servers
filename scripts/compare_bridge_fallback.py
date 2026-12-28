"""Verify the final bridge reader, including the sealed UK bridge and drainage set.

Recheck earlier releases first. Only original test inputs are replayed here.
Artificially distressed copies remain a separate test of the previous reader.
Every release has its own owner, failure and lower-load diagnostics.
"""

from __future__ import annotations

if __package__:
    from . import compare_bridge_current as current
else:
    import compare_bridge_current as current

full, u = current.full, current.u
FALLBACK = {
    "reader_commit": u.u.FALLBACK,
    "reader_sha256": u.u.FALLBACK_READER,
    "support_sha256": u.u.CURRENT_SUPPORT,
    "transport": "stdio",
}
DIRECT = (*[case for case in current.DIRECT if "_" not in case], *u.reserve.LATE)
PLAN = full.Replay(
    side="fallback",
    reader=FALLBACK,
    fresh=u.reserve.LATE,
    direct=DIRECT,
    output="bridge-fallback-2026-12-28.json",
    details={k: f"bridge-fallback-{k}-2026-12-28.json" for k in DIRECT},
    repeats="",
    review="bridge-fallback-review-2026-12-28.json",
    previous=current.PLAN.output,
    lock=u.reserve.LATE_LOCK,
    all_inputs=False,
)


def compute(
    source=full.c.EVIDENCE,
    *,
    runs=None,
    old=None,
    solo=None,
    audit=None,
    output=None,
    include_rows=False,
):
    """Baseline and last two readers remain distinguishable for every shared sheet."""
    u.check_reserve("late")
    _, pairs, _ = current.compute(source=source, include_rows=True)
    return full.evaluate(PLAN, source, pairs, runs, old, solo, audit, output, include_rows)


if __name__ == "__main__":
    full.main(compute, PLAN, __doc__)
