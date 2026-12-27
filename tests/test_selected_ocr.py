"""The manual reading diagnostic counts literal alternatives without inferring status."""

from collections import Counter

import pytest

from scripts import check_selected_ocr as review


@pytest.mark.parametrize(
    ("text", "expected", "match"),
    [
        ("AS CONSTRUCTED.", "constructed", True),
        ("AS-BUILT", "built", True),
        ("AS - BUILT", "built", True),
        ("AS BUILI", "built", False),
        ("AS CONSTRUCTED", "built", False),
        ("1.80 m", "1800", True),
        ("1800mm", "1800", True),
        ("18.00m", "1800", False),
        ("1800m", "1800", False),
        ("1800 cm", "1800", False),
        ("-1800", "1800", False),
        ("1800 ft", "1800", False),
        ("1,800", "1800", True),
        ("1.800", "1800", False),
        ("1800 1800", "1800", False),
        ("8.1800", "1800", False),
        ("01800A", "1800", False),
        ("18OO mm", "1800", False),
        ("Ø 1800 mm", "1800", True),
        ("160 R.C. DECK", "160", True),
    ],
)
def test_literal(text, expected, match):
    assert review.literal(text, expected) == match


def test_selected_points_and_orientation():
    cases = list(review.plan())
    assert len(cases) == 16
    totals = Counter()
    for case, rows, work in cases:
        assert rows.keys() == work.keys()
        for targets in work.values():
            for task, _, rect in targets:
                totals[task.partition("-")[0]] += 1
                args = review.selection(rect)
                assert set(args) == {"page", "bbox", "rotate"}
                left, top, right, bottom = args["bbox"]
                assert 0 <= left < right <= 1000 and 0 <= top < bottom <= 1000
                assert (right - left) * (bottom - top) <= 120_000
    assert totals == {"history": 20 * 4, "stamp": 34 * 4, "figure": 127 * 4}


def test_partial_agreement_and_stops():
    box = {"page": 1, "bbox": [10, 10, 50, 60], "rotate": 90}
    response = {
        "status": "partial",
        "kind": "drawing_region_review",
        "review_required": True,
        "sha256": "test",
        "readings": [
            {"text": "1250", "passes": review.PASSES[1:]},
            {"text": "1280", "passes": review.PASSES[:1]},
        ],
        "issues": ["different_readings"],
        **box,
    }
    assert review.score(response, "test", box, "1280") == {
        "returned": 3,
        "matched": 1,
        "alternatives": 2,
    }
    assert review.score({"status": "error"}, "test", box, "1280") == {"stopped": True}
