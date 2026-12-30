"""Independent location scores for the optional check on original pages."""

from collections import Counter

import pytest

from scripts import check_printed_dimensions as report


def test_grid_inventory_separates_legible_widths_from_lengths_and_unclear_labels():
    report.sheets.check_selection()
    cases = report.sheets.GRID_TRIAL
    specs = {case: report.sheets.manifest(case) for case in cases}
    refs = report.study.combined({k: s["targets"] for k, s in specs.items()}, cases)
    assert len(refs) == 30 and sum(len(s["files"]) for s in specs.values()) == 11
    assert sum(bool(t.get("review_input")) for t in refs.values()) == 2
    assert sum(not t["text_layer"] for t in refs.values()) == 6
    assert not any(t["as_built"] or t["marks"] for t in refs.values())
    assert sum(bool(t["drawing_id_sha256"]) for t in refs.values()) == 29
    assert sum(bool(t["revision_sha256"]) for t in refs.values()) == 28
    assert Counter(d["kind"] for t in refs.values() for d in t["dimensions"]) == {
        "width": 25,
        "length": 2,
    }
    rows = {k: {"readings": []} for k in refs}
    key = "lockrural/locked637x1@87"
    rows[key]["readings"].append({"bbox": [558, 500, 563, 505]})
    assert report.study.exclusion_checks(rows, refs) == {
        "compound": {"positions": 1, "flagged": []},
        "unclear": {"positions": 2, "flagged": [[key, 0]]},
    }


def test_thickthorn_selection_counts_individual_labels_and_missing_glyphs():
    (case,) = report.sheets.STRUCTURE_TRIAL
    report.sheets.check_selection()
    spec = report.sheets.manifest(case)
    (file,) = spec["files"].values()
    assert file["known_project"] and file["pages"] == list(range(29, 36))
    refs = spec["targets"]
    assert len(refs) == len({r["drawing_id_sha256"] for r in refs.values()}) == 7
    assert all(r["revision_sha256"] and not r["as_built"] for r in refs.values())
    assert Counter(d["kind"] for r in refs.values() for d in r["dimensions"]) == {
        "width": 58,
        "thickness": 12,
        "clearance": 10,
        "height": 2,
        "span": 1,
    }
    rows = {k: {"readings": []} for k in refs}
    rows["654x13@34"]["readings"].append({"bbox": [230, 823, 236, 826]})
    assert report.study.exclusion_checks(rows, refs) == {
        "invisible": {"positions": 8, "flagged": [["654x13@34", 0]]}
    }


def test_first_use_inventory_keeps_unit_controls_and_transport_routes_separate():
    report.sheets.check_selection()
    (selection,) = report.FIRST_USE.values()
    cases = set(selection)
    assert cases.isdisjoint(k for part in report.DEVELOPMENT.values() for k in part)
    specs = {k: report.sheets.manifest(k) for k in selection}
    refs = report.study.combined({k: spec["targets"] for k, spec in specs.items()}, selection)
    assert len(refs) == 35
    assert sum(len(spec["files"]) for spec in specs.values()) == 15
    assert sum(bool(t.get("review_input")) for t in refs.values()) == 3
    assert not any(t["as_built"] or t["marks"] for t in refs.values())
    assert Counter(p["kind"] for t in refs.values() for p in t["dimensions"]) == {
        "width": 22,
        "clearance": 8,
    }
    assert Counter(
        report.transport(f)
        for spec in specs.values()
        for f in spec["files"].values()
        for _ in f["pages"]
    ) == {"local": 6, "stdio": 29}
    rows = {k: {"readings": []} for k in refs}
    key = "lockspitals/locked155x5@1"
    rows[key]["readings"].append({"bbox": [389, 590, 393, 594]})
    assert report.study.exclusion_checks(rows, refs) == {
        "compound": {"positions": 3, "flagged": [[key, 0]]},
        "no_unit": {"positions": 19, "flagged": []},
    }
    for side in report.study.OVERPRINT_PAIR:
        assert report.study.groups(side, "source-trial") == {"source-trial": cases | {"review"}}


def test_reader_comparison_keeps_the_two_results_separate():
    groups = report.checked()
    counts = Counter()
    changes = Counter()
    for row in groups.values():
        assert not row["suggestions_without_unique_match"]
        assert not row["excluded_positions_flagged"]
        counts.update(row["counts"])
        changes.update(rec[3] for rec in row["additional_matches"])
    assert (counts["via_stdio"], counts["via_local"], counts["outcome_stopped"]) == (32, 178, 0)
    assert (counts["with_targets"], counts["targets"]) == (75, 381)
    assert (counts["before"], counts["revised"], counts["correct"]) == (63, 120, 268)
    assert counts["suggestions"] == counts["correct"] == counts["both"] + counts["source_only"]
    assert (counts["both"], counts["source_only"], counts["revised_only"]) == (96, 172, 24)
    assert counts["neither"] == 89 and counts["exclusions"] == 6
    assert changes == {"unresolved": 147, "wrong": 25}
    assert groups["lockpiffs"]["by_kind"]["span"]["source_only"] == 9
    assert groups["lockgrove"]["by_kind"]["clearance"]["source_only"] == 9
    assert counts["mixed_text"] == 9 and counts["translucent_text"] == 51


def test_one_position_cannot_fill_two_targets_or_mask_a_disagreement():
    ref = {"centre": [21, 27], "kind": "width", "value_mm": "5200"}
    v = {"bbox": [15, 21, 25, 31], "kind": "width", "value_mm": "5200"}
    other = dict(v, kind="span")
    assert list(report.locate([v], [ref, ref])) == [("correct", 0), ("unresolved", None)]
    assert list(report.locate([v, other], [ref])) == [("ambiguous", None)]
    assert list(report.locate([other], [ref])) == [("wrong", None)]
    assert list(report.locate([dict(v, bbox=[4, 5, 17, 31])], [ref])) == [("unresolved", None)]


def test_reader_receipts_reject_inconsistent_units_bounding_boxes_and_raw_text(tmp_path):
    path = report.study.STUDY / "source-dimensions.json"
    record = report.study.read(path)
    row = record["sets"]["lockgrove"]["TR010029-000694@37"]
    item = row["figures"][0]
    report.check_figure(item)
    for bad in (
        {"value_mm": "250"},
        {"method": "ocr"},
        {"bbox": [0, 20, 0, 22]},
        {"raw": "not a number"},
        {"note_bbox": None},
        {"text_rotation": True},
        {"printed_unit": "m"},
        {"private": "field"},
        {"label": "Elevation\nPRIVATE"},
        {"mixed_text": True},
    ):
        with pytest.raises(ValueError):
            report.check_figure({**item, **bad})
    path2 = tmp_path / path.name
    path2.write_bytes(path.read_bytes().replace(b"2500", b"2501"))
    with pytest.raises(ValueError, match="Changed printed"):
        report.checked(source=tmp_path)


def test_first_use_can_find_nothing_added_despite_development_gains():
    groups = report.checked("source-dimensions-fresh", report.FIRST_USE)
    counts = Counter()
    for row in groups.values():
        counts.update(row["counts"])
        assert not row["additional_matches"]
        assert not row["suggestions_without_unique_match"]
        assert not row["excluded_positions_flagged"]
    assert (counts["pages"], counts["targets"], counts["exclusions"]) == (35, 30, 22)
    assert (counts["via_stdio"], counts["via_local"], counts["outcome_stopped"]) == (29, 6, 0)
    assert counts["both"] == counts["correct"] == counts["suggestions"] == 5
    assert counts["neither"] == 25 and counts["mixed_text"] == 5
    assert groups["lockspitals"]["counts"]["correct"] == 5
    assert groups["lockplatforms"]["counts"]["before"] == 4
    assert not groups["lockplatforms"]["counts"]["revised"]
    assert groups["lockinshes"]["counts"]["unresolved"] == 15
