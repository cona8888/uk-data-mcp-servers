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


def test_new_readings_remain_separate_from_known_sheets_and_revisions():
    assert len(w.ps.study.issue_checks()) == 3
    standard = w.ps.study.compute("width-trial")
    results = standard["comparisons"]["overprints"]
    road = results["highways"]
    assert (road["pair"]["before"], road["pair"]["after"], road["targets"]) == (4, 15, 0)
    assert [side["time_limited"] for side in road["calls"]] == [2, 1]
    assert results["rail"]["drawing_id"]["lost"] == 1
    for entry in standard["exclusions"].values():
        assert entry == {"compound": {"positions": 2, "flagged": []}}
    assert results["illustrations"]["targets"] == 40
    assert results["profiles_and_details"]["targets"] == 1
    assert not any(
        a["dimensions"].get("correct") for r in results.values() for a in r["observations"]
    )
    title = w.ps.titles.checked_record("source-titles-width-trial")["summary"]
    assert sum(t.get("pair_correct", 0) for t in title.values()) == 4
    pdf = w.ps.checked("source-dimensions-width-trial", w.ps.WIDTH_TRIAL)
    assert sum(o["counts"].get("unresolved", 0) for o in pdf.values()) == 41
    n = sum((Counter(m) for m in w.checked(w.FRESH).values()), Counter())
    assert (n["pairs"], n["widths"], n["render_limit"]) == (24, 41, 6)
    assert not (n["reported"] or n["correct_pair"] or n["wrong_pair"])
    assert n["partial"] == 21


@pytest.mark.parametrize(
    "trial,pages,pairs,widths,all_positions,earlier_pairs,later_pairs",
    [("grid", 30, 28, 25, 27, 7, 19), ("structure", 7, 7, 58, 83, 1, 1)],
)
def test_new_positions_and_fields_stay_separate(
    trial, pages, pairs, widths, all_positions, earlier_pairs, later_pairs
):
    name = trial + "-trial"
    cases = w.ps.titles.TRIALS[trial]
    record = w.ps.study.compute(name)
    results = record["comparisons"]["overprints"]
    assert sum(r["targets"] for r in results.values()) == all_positions
    assert not any(a["flagged"] for side in record["exclusions"].values() for a in side.values())
    for i in range(2):
        for group in results.values():
            counts = group["observations"][i]
            assert not counts["complete_wrong_pairs"] and not counts["marked"]
            assert not counts["extraction_stops"] and not counts["assurance_stops"]
            assert not counts["dimensions"].get("correct")
        assert results["highways"]["observations"][i]["complete_pairs"] == (
            11 if trial == "grid" else 7
        )
        if trial == "grid":
            assert results["structures"]["observations"][i]["unique_nearby"] == {"needs_label": 2}
    earlier, later = w.ps.titles.trial_records(trial)
    for run, expected in [(earlier, earlier_pairs), (later, later_pairs)]:
        n = sum(map(Counter, run["summary"].values()), Counter())
        assert n["pages"] == pages and n["pair_correct"] == expected
        assert n["pair_incomplete"] == pairs - expected and not n["pair_wrong"]
    first, _ = w.checked_record(cases)
    second, score = w.checked_record(cases, retest=True)
    assert first["sets"] == second["sets"]
    n = sum(map(Counter, score.values()), Counter())
    assert (n["widths"], n["unresolved"], n["reported"]) == (widths, widths, 0)
    assert n["render_limit"] == (2 if trial == "grid" else 0)
    pdf = w.ps.checked(trial + "-dimensions", w.ps.TRIALS[trial])
    assert sum(i["counts"].get("unresolved", 0) for i in pdf.values()) == all_positions
    assert all(not i["excluded_positions_flagged"] for i in pdf.values())


def test_open_section_replay_changes_only_the_m5_limit_description():
    first, _ = w.checked_record()
    later, results = w.checked_record(retest=True)
    counts = sum(map(Counter, results.values()), Counter())
    assert (counts["sheets"], counts["partial"], counts["render_limit"]) == (261, 247, 14)
    assert counts["reported"] == counts["correct"] == 19
    assert (counts["correct_pair"], counts["pairs"], counts["widths"]) == (11, 214, 288)
    changes = {}
    for case, rows in first["sets"].items():
        for key, row in rows.items():
            new = later["sets"][case][key]
            if new != row:
                changes[key] = row["outcome"], new["outcome"]
                assert new == {**row, "outcome": "render_limit"}
    assert changes == {"TR010063-001118@20": ("unreadable", "render_limit")}


def test_open_section_retest_preserves_the_first_misses_and_the_incomplete_extent():
    first, _ = w.checked_record(w.FRESH)
    later, results = w.checked_record(w.FRESH, retest=True)
    assert first["reader"] != later["reader"]
    counts = sum((Counter(r) for r in results.values()), Counter())
    assert counts["reported"] == counts["correct"] == 40
    assert counts["widths"] == 41 and counts["unresolved"] == 1
    assert not (counts["outside"] or counts["correct_pair"] or counts["wrong_pair"])
    assert (counts["render_limit"], counts["partial"]) == (5, 22)
    assert counts["check_partial_extent"] == counts["check_cad_strips"] == 1
    for case, rows in first["sets"].items():
        for key, row in rows.items():
            assert row["sha256"] == later["sets"][case][key]["sha256"]
    with pytest.raises(ValueError, match="reader"):
        w.verify(first, w.FRESH)
    row = later["sets"]["lockopen"]["locked556x1@16"]
    total, *parts = row["figures"]
    assert total["value_mm"] == "47000" and sum(int(i["value_mm"]) for i in parts) == 44300
    assert all("extent_bbox" in it and "chain_bbox" not in it for it in row["figures"])
