"""Fix the repeat selection before running the isolated readers."""

from copy import deepcopy

import pytest

from scripts import bridge_sheet_repeats as repeats


def controls():
    record = {
        "score": {},
        "sha256": "a" * 64,
        "status": "checked",
        "issues": [],
        "queries": ["document_mismatch"],
    }
    rows = {
        "ok": record,
        "limit": dict(record, issues=["ocr_time_limit"]),
        "lost": dict(record, issues=["document_time_limit"]),
        "stopped": dict(record, status="stopped"),
        "unstopped": record,
    }
    after = {**rows, "lost": record, "stopped": record, "unstopped": dict(record, queries=[])}
    return rows, after


def test_repeat_selection_uses_the_union_and_keeps_the_prior_stress_case():
    before, after = controls()
    prior, extra = repeats.EXTRA
    batches = {case: (before, after) for case in ["film28", "lockregional", "copier"]}
    batches[prior] = ({extra: before["ok"]}, {extra: after["ok"]})
    expected = deepcopy(batches)
    chosen, why = repeats.selection(batches)
    for case in ("film28", "lockregional"):
        for rows in chosen[case]:
            assert set(rows) == {"limit", "lost", "stopped", "unstopped"}
        assert why[f"{case}/lost"] == ["limit"]
        assert why[f"{case}/limit"] == ["limit"]
    for rows in chosen["copier"]:
        assert set(rows) == {"stopped", "unstopped"}
    assert why[f"{prior}/{extra}"] == ["intermediate"]
    assert len(why) == 11
    assert batches == expected


def test_repeat_does_not_ignore_changed_inputs_outside_the_selection():
    a, b = controls()
    b["ok"] = dict(a["ok"], sha256="b" * 64)
    with pytest.raises(ValueError, match="Different page bytes"):
        repeats.selection({"structures": (a, b)})
    with pytest.raises(ValueError, match="Different case labels"):
        repeats.selection({"structures": (a, {"ok": a["ok"]})})
    with pytest.raises(ValueError, match="Nothing to repeat"):
        repeats.selection({"structures": ({"ok": a["ok"]}, {"ok": a["ok"]})})


def test_stops_and_limits_can_overlap():
    a, b = controls()
    b["lost"] = dict(b["lost"], queries=[])
    _, why = repeats.selection({"trial27": (a, b)})
    assert why["trial27/lost"] == ["stop", "limit"]
