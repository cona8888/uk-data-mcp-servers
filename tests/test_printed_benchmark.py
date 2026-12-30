"""Independent location scores for the optional check on original pages."""

from collections import Counter

import pytest

from scripts import check_printed_dimensions as report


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
