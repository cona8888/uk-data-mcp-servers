"""A positioned number is not a label or a resolved disagreement."""

from copy import deepcopy

import pytest

from scripts import compare_bridge_extension as study

SHA = "f" * 64
VALUE = {"bbox": [100, 100, 130, 120], "value_mm": "2750", "kind": "unassigned", "method": "ocr"}
POINT = {"centre": [115, 110], "value_mm": "2750", "kind": "width"}


def results(first, second, manual=None, digest=SHA):
    a = {"one": {"sha256": SHA, "readings": first}}
    b = {"one": {"sha256": digest, "dimensions": second, "manual_checks": manual or []}}
    return study.comparison(a, b, {"one": {"dimensions": [POINT]}})


def test_dispute_is_excluded_even_when_one_value_happens_to_be_right():
    got = results([{**VALUE, "value_mm": "2760"}], [VALUE])
    assert got["disputes"] == {"one": [{"standard": 0, "bridge": 0, "disagree": True}]}
    stats = got["counts"]
    assert stats["bridge_value"] == stats["bridge_alone"] == 1
    assert stats["primary_value"] == stats["potential_review"] == 0
    assert stats["possible_conflict"] == stats["overlaps"] == stats["conflicts"] == 1
    # Two very different boxes covering the same reference point are
    # insufficient to link on screen. The comparison must still abstain.
    wide = {**VALUE, "value_mm": "3750", "bbox": [10, 100, 200, 120]}
    unlinked = results([VALUE], [wide])
    assert not unlinked["disputes"]
    assert unlinked["counts"]["possible_conflict"] == 1
    assert unlinked["counts"]["potential_review"] == 0


def test_match_requires_unique_point_and_unique_figure_on_same_sheet():
    assert study.matched([POINT, POINT], [VALUE]) == [False, False]
    assert study.matched([POINT], [VALUE, VALUE]) == [False]
    assert study.matched([POINT], [{**VALUE, "bbox": [200, 300, 210, 320]}]) == [False]
    assert study.matched([POINT], [VALUE]) == [True]
    with pytest.raises(ValueError, match="different working sheets"):
        results([VALUE], [VALUE], digest="a" * 64)
    with pytest.raises(ValueError, match="Mismatched review set"):
        study.comparison({}, {"one": {}}, {})


def test_count_once_and_leave_manual_areas_out():
    box = {"bbox": VALUE["bbox"]}
    for first, second in (([VALUE], []), ([], [VALUE]), ([VALUE], [VALUE])):
        stats = results(first, second, [box])["counts"]
        assert stats["points"] == stats["manual_area"] == stats["potential_review"] == 1
        assert stats["both"] == int(bool(first and second))
    only_manual = results([], [], [box])["counts"]
    assert only_manual["manual_area"] == 1
    assert only_manual["potential_review"] == 0


def test_extension_selection_preserves_subsets_and_locked_references():
    spec = study.manifest()
    assert len(spec["files"]) == 9
    assert len(spec["targets"]) == 37
    groups = study.groups(spec)
    assert len(groups["design"]) == 22
    assert len(groups["forth_inspection"]) == 5
    assert len(groups["new_files"]) == 16
    assert len(groups["earlier_files"]) == 6
    assert set(groups["design"]) == set(groups["new_files"] + groups["earlier_files"])
    assert len(groups["us_controls"]) == 3
    assert len(groups["us_records"]) == 5
    assert len(groups["australia"]) == 2
    dims = {k: len(r["dimensions"]) for k, r in spec["targets"].items()}
    assert sum(dims.values()) == 114
    assert sum(dims[k] for k in groups["uk"]) == 110
    assert sum(dims[k] for k in groups["design"]) == 94


def test_visual_checks_require_covered_sheets_and_actual_readings():
    traces = {"panel": {"one": {"sha256": SHA, "readings": [VALUE], "off_panel": []}}}
    packed = {"observations": 1, "sha256": study.c.fingerprint([VALUE]), "exceptions": {}}
    review = {"panel": {"inputs": study.c.fingerprint({"one": SHA}), "pages": {"one": packed}}}
    assert study.verify_audits(traces, review)["panel"]["readings"] == 1
    changed = deepcopy(traces)
    changed["panel"]["one"]["readings"][0]["value_mm"] = "75"
    with pytest.raises(ValueError):
        study.verify_audits(changed, review)
    with pytest.raises(ValueError, match="audit set"):
        study.verify_audits(traces, {})
    review["panel"]["inputs"] = SHA
    with pytest.raises(ValueError, match="Different sheets"):
        study.verify_audits(traces, review)
