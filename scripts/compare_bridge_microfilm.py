"""Compare the microfilm reader with the previous release, including all stressed copies.

The two interim readers cover original test inputs only. For the other
inputs the preceding results are the last full replay. Check all three
links before applying any changes. No channel inherits an untested result.
"""

from __future__ import annotations

if __package__:
    from . import compare_bridge_historical as prior
else:
    import compare_bridge_historical as prior

full, u = prior.full, prior.u
archive, fallback = prior.prior.current, prior.prior
MICROFILM = {
    "reader_commit": u.u.MICROFILM,
    "reader_sha256": u.u.MICROFILM_READER,
    "support_sha256": u.u.CURRENT_SUPPORT,
    "transport": "stdio",
}
DIRECT = (*archive.DIRECT, *fallback.PLAN.fresh, *prior.PLAN.fresh, *u.reserve.FILM)
AUDITED = (*DIRECT, *u.REVIEW_HISTORY)
PLAN = full.Replay(
    side="microfilm",
    reader=MICROFILM,
    fresh=u.reserve.FILM,
    direct=DIRECT,
    output="bridge-microfilm-2026-12-28.json",
    details={k: f"bridge-microfilm-{k.replace('_', '-')}-2026-12-28.json" for k in DIRECT},
    repeats="bridge-microfilm-repeat-2026-12-28.json",
    review="bridge-microfilm-review-2026-12-28.json",
    previous=prior.PLAN.output,
    lock=u.reserve.FILM_LOCK,
)


def stages(source):
    """Reconstruct the last complete comparison and the two original-only studies."""
    u.check_reserve("late")
    u.check_reserve("trial27")
    u.check_reserve("film28")
    _, base, review = archive.compute(source=source, include_rows=True)
    _, mid, mid_review = full.evaluate(
        fallback.PLAN, source, base, None, None, None, None, None, True
    )
    _, last, last_review = full.evaluate(
        prior.PLAN, source, mid, None, None, None, None, None, True
    )
    return (base, review), (mid, mid_review), (last, last_review)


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
    """Match the baseline on every input. Use the latest available predecessor per case."""
    (base, _), _, (last, _) = stages(source)
    return full.evaluate(PLAN, source, base | last, runs, old, solo, audit, output, include_rows)


if __name__ == "__main__":
    full.main(compute, PLAN, __doc__)
