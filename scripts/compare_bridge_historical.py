"""Replay the historical reader against the previous release and the fresh UK sample.

Verify the independent sample and the complete chain of earlier paired receipts.
The degraded copies were run on earlier readers and remain separate.
"""

from __future__ import annotations

if __package__:
    from . import compare_bridge_fallback as prior
else:
    import compare_bridge_fallback as prior

full, u = prior.full, prior.u
HISTORICAL = {
    "reader_commit": u.u.HISTORICAL,
    "reader_sha256": u.u.HISTORICAL_READER,
    "support_sha256": u.u.CURRENT_SUPPORT,
    "transport": "stdio",
}
DIRECT = (*prior.DIRECT, *u.reserve.TRIAL)
PLAN = full.Replay(
    side="historical",
    reader=HISTORICAL,
    fresh=u.reserve.TRIAL,
    direct=DIRECT,
    output="bridge-historical-2026-12-28.json",
    details={k: f"bridge-historical-{k}-2026-12-28.json" for k in DIRECT},
    repeats="",
    review="bridge-historical-review-2026-12-28.json",
    previous=prior.PLAN.output,
    lock=u.reserve.TRIAL_LOCK,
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
    """Check both the change from baseline and the change since the previous reader."""
    u.check_reserve("trial27")
    _, pairs, _ = prior.compute(source=source, include_rows=True)
    return full.evaluate(PLAN, source, pairs, runs, old, solo, audit, output, include_rows)


if __name__ == "__main__":
    full.main(compute, PLAN, __doc__)
