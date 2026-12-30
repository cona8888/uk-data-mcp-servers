"""Keep visible width evidence separate from earlier standard and PDF results."""

import json
from collections import Counter

import pytest

from scripts import check_printed_widths as w


def test_width_panel_and_development_replay():
    w.sheets.check_selection()
    assert set(w.FRESH).isdisjoint(w.KNOWN)
    rows = [r for k in w.FRESH for r in w.sheets.manifest(k)["targets"].values()]
    assert len(rows) == 27
    assert sum(bool(t.get("review_input")) for t in rows) == 13
    assert sum(bool(t["dimensions"]) for t in rows) == 3
    assert sum(bool(t["revision_sha256"] and t["drawing_id_sha256"]) for t in rows) == 24
    assert not any(t["as_built"] or t["marks"] for t in rows)
    assert Counter(d["kind"] for t in rows for d in t["dimensions"]) == {"width": 41}
    assert all(not t["dimensions"] for t in w.sheets.manifest("locknewplans")["targets"].values())
    results = w.checked()
    n = sum((Counter(s) for s in results.values()), Counter())
    assert (
        n["sheets"] == 261
        and n["partial"] == 247
        and n["unreadable"] == 1
        and n["render_limit"] == 13
    )
    assert n["correct_pair"] == 11 and n["pairs"] == 214 and n["wrong_pair"] == 0
    assert n["reported"] == n["correct"] == 19 and n["widths"] == 288 and n["outside"] == 0


def test_printed_width_evidence_cannot_silently_change():
    raw = (w.ps.study.STUDY / "printed-widths.json").read_bytes()
    record = json.loads(raw)
    rows = record["sets"]["lockinshes"]
    row = next(iter(rows.values()))
    items = row["figures"]
    item = items[0]
    with pytest.raises(ValueError, match="unit"):
        w.check_figures([{**item, "printed": item["printed"].rstrip("m")}])
    with pytest.raises(ValueError, match="chain"):
        w.check_figures([{**item, "printed": "0.5m", "value_mm": "500"}, *items[1:]])
    with pytest.raises(ValueError, match="Duplicated"):
        w.check_figures(items + items)
    with pytest.raises(ValueError, match="title"):
        w.check_row({**row, "title": {**row["title"], "drawing_id": "extra"}})
    row["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="digest"):
        w.metrics("lockinshes", rows)
    record["sets"]["highways"]["a303"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="National Highways"):
        w.metrics("highways", record["sets"]["highways"])


def test_replay_rejects_unexpected_errors():
    with pytest.raises(ValueError, match="installation"):
        w.reduce_row(
            b"x",
            {"status": "error", "error": {"message": w.visible_labels.MESSAGES["ocr_unavailable"]}},
        )
    row = w.reduce_row(
        b"x",
        {"status": "error", "error": {"message": w.visible_labels.MESSAGES["check_render_limit"]}},
    )
    assert row["outcome"] == "render_limit"
    with pytest.raises(ValueError, match="failure"):
        w.check_row({**row, "figures": []})
