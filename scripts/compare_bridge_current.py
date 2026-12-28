"""Compare the archive reader with the pre-study version on identical inputs.

Read, verify and rescore all earlier replays first. The last sample includes
57 new UK bridge sheets and nine controls. The optional cross-check and the
serial diagnostics never contribute to automatic first-pass scores.
"""

from __future__ import annotations

if __package__:
    from . import compare_bridge_release as full
else:
    import compare_bridge_release as full

u = full.u
CURRENT = {
    "reader_commit": u.u.CURRENT,
    "reader_sha256": u.u.CURRENT_READER,
    "support_sha256": u.u.CURRENT_SUPPORT,
    "transport": "stdio",
}
PROOF = u.reserve.PROOF
DIRECT = (*full.DIRECT, *PROOF)
AUDITED = (*DIRECT, *u.REVIEW_HISTORY)
PLAN = full.Replay(
    side="current",
    reader=CURRENT,
    fresh=PROOF,
    direct=DIRECT,
    output="bridge-current-2026-12-28.json",
    details={k: f"bridge-current-{k.replace('_', '-')}-2026-12-28.json" for k in DIRECT},
    repeats="bridge-current-repeat-2026-12-28.json",
    review="bridge-current-review-2026-12-28.json",
    previous=full.OUTPUT,
    lock=u.reserve.PROOF_LOCK,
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
    """Only the new proof set is a test of first exposure for this reader."""
    u.check_reserve("proof")
    _, pairs, _ = full.compute(source=source, include_rows=True)
    return full.evaluate(PLAN, source, pairs, runs, old, solo, audit, output, include_rows)


if __name__ == "__main__":
    full.main(compute, PLAN, __doc__)
