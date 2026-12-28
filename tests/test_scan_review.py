"""Offline checks for the public scan benchmark. These tests do not contact publishers."""

from __future__ import annotations

import io
import json
from copy import deepcopy

import pytest
from PIL import Image

from scripts import check_scan_review as scan
from scripts import compare_scan_review as compare
from scripts import retry_scan_stops as retry


def reading(**values):
    return {
        "page": 1,
        "kind": "width",
        "value_mm": "1800",
        "unit": "mm",
        "printed_unit": "m",
        "unit_basis": "value",
        "method": "ocr",
        "bbox": [100, 200, 180, 219],
        "label_bbox": [20, 200, 90, 219],
        "review_required": True,
        **values,
    }


POINT = {"kind": "width", "centre": [135, 210], "value_mm": "1800"}


def observed(*items, targets=(POINT,)):
    doc = {"status": "partial", "fields": {}, "dimensions": list(items)}
    ref = {"dimensions": list(targets)}
    result = scan.extras(doc, ref)
    compare.verify_locations(result, ref)
    return result


def test_grid_spacing_is_a_distinct_measurement():
    target = {**POINT, "kind": "spacing"}
    assert observed(reading(kind="spacing"), targets=(target,))["targets"][0]["located"] == "correct"
    assert observed(reading(kind="spacing"))["targets"][0]["located"] == "wrong"
    with pytest.raises(ValueError, match="Invalid dimension receipt"):
        observed(reading(kind="unknown_kind"))


def test_dimension_scoring_distinguishes_location_kind_value_and_duplicate_candidates():
    correct = observed(reading())
    assert correct["targets"] == [{"kind": "width", "located": "correct", "value_only": True}]
    assert correct["off_panel"] == []
    elsewhere = observed(reading(bbox=[200, 200, 245, 220]))
    assert elsewhere["targets"] == [{"kind": "width", "located": "unresolved", "value_only": True}]
    assert elsewhere["off_panel"] == [0]
    for other in (reading(value_mm="1801"), reading(kind="height")):
        assert observed(other)["targets"][0]["located"] == "wrong"
        ambiguous = observed(other, reading())
        assert ambiguous["targets"][0]["located"] == "ambiguous"
        assert ambiguous["off_panel"] == [0, 1]
    once = observed(reading(), targets=(POINT, POINT))
    assert once["targets"][1] == {"kind": "width", "located": "unresolved", "value_only": False}
    correct["readings"][0]["value_mm"] = "990"
    with pytest.raises(ValueError, match="location"):
        compare.verify_locations(correct, {"dimensions": [POINT]})


@pytest.mark.parametrize(
    "invalid",
    [
        {"review_required": False},
        {"method": "guess"},
        {"bbox": [20, 45, 21, 45]},
        {"value_mm": "NaN"},
        {"value_mm": "0"},
        {"unit": "ft"},
        {
            "unit_basis": "sheet_note",
            "unit_note": {"unit": "cm", "bbox": [1, 1, 2, 2], "raw": "in cm"},
        },
        {"kind": "unassigned"},
        {"label_bbox": []},
    ],
)
def test_unsafe_or_untraceable_reading_cannot_count(invalid):
    with pytest.raises(ValueError):
        scan.check_trace(reading(**invalid))


def test_hints_are_separate_from_positive_status_and_location():
    box = [470, 470, 510, 510]
    doc = {"fields": {}, "stamp_hints": [{"label": "Possible oval stamp", "bbox": box}]}
    ref = {"marks": [{"kind": "stamp", "centre": [490, 490]}], "dimensions": []}
    result = scan.extras(doc, ref)
    assert result["hint_only"] and result["oval_matches"]
    assert result["mark_matches"] == []
    compare.verify_locations(result, ref)
    doc["fields"]["document_type"] = {
        "state": "candidate",
        "value": "as-built",
        "occurrences": [{"page": 1, "bbox": [12, 12, 21, 21], "normalised": "as-built"}],
    }
    result = scan.extras(doc, ref)
    assert result["mark_matches"] == []
    doc["fields"]["document_type"]["occurrences"][0]["bbox"] = box
    assert scan.extras(doc, ref)["mark_matches"] == ["stamp"]


def test_paired_results_keep_losses_abstentions_and_false_candidates_separate():
    left = {
        str(i): {"score": {"drawing_id": v}}
        for i, v in enumerate(["correct", "unresolved", "wrong", "correct", "blank"])
    }
    right = {
        str(i): {"score": {"drawing_id": v}}
        for i, v in enumerate(["correct", "correct", "unresolved", "wrong", "spurious"])
    }
    assert compare.changes(left, right, "drawing_id") == {
        "eligible": 4,
        "before": 2,
        "after": 2,
        "gained": 1,
        "lost": 1,
        "wrong": [1, 1],
        "spurious": [0, 1],
    }


def test_centre_check_disambiguates_rows_but_cannot_double_credit_one_box():
    second = {**POINT, "centre": [135, 215]}
    refs = {"S": {"dimensions": [POINT, second]}}
    adjacent = [reading(bbox=[100, y, 180, y + 4]) for y in [208, 213]]
    row = observed(*adjacent, targets=(POINT, second))
    assert compare.centre_check({"S": row}, refs) == {"correct": 2}
    row = observed(reading(), targets=(POINT, second))
    assert compare.centre_check({"S": row}, refs) == {"ambiguous": 2}


def test_scan_benchmark_rejects_layout_only_workers():
    with pytest.raises(ValueError, match="OCR"):
        scan.extras({"problems": [{"problem": "ocr_unavailable"}]}, {"dimensions": []})
    with pytest.raises(ValueError, match="OCR"):
        compare.verify_title("input", {"score": {}, "issues": ["ocr_unavailable"]}, {})


def test_runner_validates_one_pinned_source_at_a_time(tmp_path):
    sample = scan.nh.ROOT / "src/uk_data_mcp/assurance/samples/title-layout.pdf"
    data = sample.read_bytes()
    info = {
        "kind": "drawing",
        "total": 1,
        "text_layer": True,
        "bytes": len(data),
        "sha256": scan.nh.digest(data),
    }
    manifest = tmp_path / "selection.json"
    manifest.write_text(
        json.dumps(
            {
                "files": {"a": info, "b": info},
                "targets": {"a@1": {}, "b@1": {}},
            }
        )
    )
    (tmp_path / "a.pdf").write_bytes(data)
    (tmp_path / "b.pdf").write_bytes(data[::-1])
    items = scan.check.sheets("verify", tmp_path, False, source=(manifest, "."))
    assert next(items) == ("a@1", data, {})
    with pytest.raises(ValueError, match="Source changed"):
        next(items)


def test_stops_remain_in_the_denominator():
    ref = {"drawing_id": "T1", "revision": "A", "as_built": True}
    row = {
        "sha256": "1" * 64,
        "score": scan.check.score({}, ref),
        "issues": ["worker_stopped"],
        "status": "stopped",
        "methods": {},
        "queries": [],
        "readings": [],
    }
    compare.verify_title("T", row, ref)
    report = compare.compare({"T": row}, {"T": row})
    assert report["pair"]["eligible"] == 1
    assert report["pair"]["after"] == 0
    for summary in report["observations"]:
        assert summary["extraction_stops"] == summary["assurance_stops"] == 1
        assert summary["held"] == 0
    with pytest.raises(ValueError, match="stopped"):
        compare.verify_title("T", {**row, "readings": [reading()]}, ref)


def test_wrong_manifest_changed_page_and_stale_totals_fail_closed():
    group = compare.receipt("scan-check", "before")
    compare.verify_panel(group, scan.CHECK)
    first = group["sets"]["check"]
    with pytest.raises(ValueError, match="groups"):
        compare.verify_panel({**group, "sets": {}}, scan.CHECK)
    with pytest.raises(ValueError, match="manifest"):
        compare.verify_panel({**group, "sources_sha256": {}}, scan.CHECK)
    rows = first["rows"]
    other = deepcopy(rows)
    next(iter(other.values()))["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="bytes"):
        compare.compare(rows, other)
    first["summary"]["included"] += 1
    with pytest.raises(ValueError, match="Stale"):
        compare.verify_panel(group, scan.CHECK)


def test_stress_variants_keep_labels_attached_and_do_not_change_the_reference():
    fixture = scan.nh.ROOT / "src/uk_data_mcp/assurance/samples/title-layout.pdf"
    original = {"marks": [{"kind": "stamp", "centre": [900, 790]}], "dimensions": [POINT]}
    ref = deepcopy(original)
    for case, extrema in [("mono", (0, 255)), ("faded", (245, 255)), ("degraded", (230, 255))]:
        data, moved = scan.scanned_copy(fixture.read_bytes(), ref, case)
        with Image.open(io.BytesIO(data)) as image:
            assert image.format == "TIFF" and image.getextrema() == extrema
            assert len(data) <= scan.nh.MAX_PDF
        if case == "degraded":
            assert moved["marks"][0]["centre"][0] < 900
            assert moved["marks"][0]["centre"][1] > 790
            assert moved["dimensions"][0]["centre"][0] > POINT["centre"][0]
        else:
            assert moved == original
    assert ref == original


def test_offline_rotation_geometry_matches_expansion_and_checks_printed_positions():
    sizes = compare.read(compare.PUBLIC / "scan-raster-sizes-2026-12-25.json")
    for group in sizes.values():
        assert all(0 < min(v) <= 4201 and 4200 <= max(v) <= 4201 for v in group.values())
    ref = {"marks": [{"kind": "stamp", "centre": [900, 790]}], "dimensions": [POINT]}
    for size in {(151, 100), (100, 151), (148, 111), (200, 200)}:
        bounds = Image.new("L", size).rotate(-scan.TILT, expand=True).size
        target = scan.rotated_targets(ref, size, bounds)
        assert target["dimensions"][0]["centre"] != POINT["centre"]
        with pytest.raises(ValueError, match="rotation bounds"):
            scan.rotated_targets(ref, size, size)
    group = compare.receipt("scan-check-copies", "before")
    copy = group["sets"]["check_degraded"]
    row = next(r for r in copy["rows"].values() if r["targets"])
    row["targets"][0]["located"] = "correct"
    copy["summary"] = scan.summary(copy["rows"])
    with pytest.raises(ValueError, match="dimension location"):
        compare.verify_panel(group, scan.CHECK, copies=True)


def test_offline_assessment_checks_box_extents_and_number_provenance():
    ref = {"dimensions": [POINT]}
    row = observed(reading())
    row["readings"][0]["bbox"][0] = -1
    with pytest.raises(ValueError, match="box"):
        compare.verify_locations(row, ref)
    row["readings"][0].update(bbox=reading()["bbox"], method="estimate")
    with pytest.raises(ValueError, match="dimension receipt"):
        compare.verify_locations(row, ref)


def test_release_checks_previous_files_and_prior_identifiers_independently():
    spec = compare.read(scan.RELEASE)
    compare.verify_release(spec)
    known = next(k for k, v in spec["targets"].items() if v.get("prior_number"))
    spec["targets"][known].pop("prior_number")
    with pytest.raises(ValueError, match="overlap"):
        compare.verify_release(spec)
    spec["targets"][known]["prior_number"] = True
    old_file = next(iter(compare.read(scan.SOURCE)["files"].values()))
    spec["files"][known.split("@")[0]]["sha256"] = old_file["sha256"]
    with pytest.raises(ValueError, match="Repeated"):
        compare.verify_release(spec)


def test_matched_stamps_can_move_while_the_total_stays_the_same():
    def stamped(visible):
        return {
            "sha256": "1" * 64,
            "score": {"as_built": "correct"},
            "queries": ["document_mismatch"],
            "status": "partial",
            "has_stamp": True,
            "mark_matches": ["stamp" if visible else "revision"],
        }

    old = {"x": stamped(True), "y": stamped(False)}
    new = {"x": stamped(False), "y": stamped(True)}
    row = compare.compare(old, new)
    assert row["stamps_gained"] == row["stamps_lost"] == 1
    assert row["stamp_pages"] == row["as_built"]["after"] == 2
    assert [r["stamp_hits"] for r in row["observations"]] == [1, 1]


def test_one_incorrect_field_does_not_imply_both_were_returned():
    rows = {
        str(idx): {
            "sha256": "c" * 64,
            "queries": ["document_mismatch"],
            "status": "partial",
            "score": {"drawing_id": "wrong", "revision": rev, "pair": "wrong"},
        }
        for idx, rev in enumerate(("wrong", "correct", "unresolved"))
    }
    result = compare.compare(rows, rows)
    assert result["pair"]["wrong"] == [3, 3]
    for summary in result["observations"]:
        assert summary["complete_pairs"] == summary["complete_wrong_pairs"] == 2


def test_copier_controls_require_distinct_cases_and_evidence_for_positive_scores():
    receipt = compare.receipt("scan-copier", compare.FINAL)
    rows = compare.verify_copier(receipt)
    assert set(rows) == {"rim", "shadow", "streak", "dust"}
    assert len({r["sha256"] for r in rows.values()}) == 4
    row = rows["dust"]
    row["queries"] = ["measurement_unresolved"]
    with pytest.raises(ValueError, match="mismatch warning"):
        compare.verify_copier(receipt)
    row["queries"] = ["document_mismatch"]
    row["methods"].pop("document_type")
    with pytest.raises(ValueError, match="as-built evidence"):
        compare.verify_copier(receipt)
    rows.pop("dust")
    with pytest.raises(ValueError, match="Missing copier"):
        compare.verify_copier(receipt)


def test_new_scans_distinguish_previously_seen_files_from_repeated_pages():
    spec = compare.read(scan.ORIGINALS)
    compare.verify_release(spec, scan.ORIGINALS)
    pages = spec["targets"]
    prior = next(k for k, v in pages.items() if v.get("prior_file") and not v.get("non_drawing"))
    pages[prior].pop("prior_file")
    with pytest.raises(ValueError, match="Repeated or unknown page"):
        compare.verify_release(spec, scan.ORIGINALS)
    pages[prior]["prior_file"] = True
    original = compare.read(scan.CONFIRM)["files"]["s5-b2"]
    page = original["pages"][0]
    spec["files"]["s5-b2"]["pages"].append(page)
    pages[f"s5-b2@{page}"] = deepcopy(pages["s5-b2@1"])
    with pytest.raises(ValueError, match="Repeated or unknown page"):
        compare.verify_release(spec, scan.ORIGINALS)


def test_file_counts_do_not_treat_series_of_stamps_as_independent_sources():
    spec = compare.read(scan.FIELD)
    keys = [
        k
        for k, target in spec["targets"].items()
        if not target.get("duplicate_of") and not target.get("non_drawing")
    ]
    assert len(keys) == 89
    assert compare.file_counts(spec, keys) == {
        "source_files": 77,
        "target_files": 31,
        "stamp_files": 2,
    }


def test_unseen_reference_set_has_no_reused_files_and_audits_its_stamps():
    spec = compare.read(scan.HOLDBACK)
    compare.verify_release(spec, scan.HOLDBACK)
    targets = spec["targets"]
    keys = {k for k, v in targets.items() if not v.get("duplicate_of")}
    assert len(keys) == 98
    assert compare.file_counts(spec, keys) == {
        "source_files": 47,
        "stamp_files": 3,
        "target_files": 18,
    }
    assert sum(len(targets[k]["dimensions"]) for k in keys) == 55
    sizes = compare.read(scan.check.PUBLIC / "scan-raster-sizes-2026-12-25.json")
    assert sizes["holdback"].keys() == keys
    assert all(max(size) == 4200 for size in sizes["holdback"].values())
    stamp_keys = [k for k in keys if any(m["kind"] == "stamp" for m in targets[k]["marks"])]
    assert len(stamp_keys) == 18
    assert sum(bool(targets[k].get("viewing_copy")) for k in stamp_keys) == 14
    assert not any(
        targets[k]["as_built"]
        for k in keys
        if targets[k].get("construction_record_only") or targets[k].get("unselected_option")
    )
    for v in targets.values():
        for original in v.get("duplicate_of", []):
            assert original in keys
            assert v["drawing_id_sha256"] == targets[original]["drawing_id_sha256"]
    # A new name for a previously seen source must not earn holdback credit.
    key = stamp_keys[0].partition("@")[0]
    spec["files"][key]["sha256"] = next(iter(compare.read(scan.FIELD)["files"].values()))["sha256"]
    with pytest.raises(ValueError, match="Repeated or unknown page"):
        compare.verify_release(spec, scan.HOLDBACK)


def test_final_unseen_references_distinguish_new_files_from_new_drawing_numbers():
    spec = compare.read(scan.INDEPENDENT)
    compare.verify_release(spec, scan.INDEPENDENT)
    targets = spec["targets"]
    eligible = {
        k: t for k, t in targets.items() if not (t.get("duplicate_of") or t.get("non_drawing"))
    }
    assert len(targets) == 79 and len(eligible) == 74
    assert compare.file_counts(spec, eligible) == {
        "source_files": 22,
        "stamp_files": 2,
        "target_files": 6,
    }
    refs = list(eligible.values())
    assert sum(not t["text_layer"] for t in refs) == 42
    assert sum(len(t["dimensions"]) for t in refs) == 32
    assert sum(bool(t.get("issue_box")) for t in refs) == 13
    assert sum(t["as_built"] for t in refs) == 23
    assert sum(bool(t.get("prior_number")) for t in refs) == 1
    assert sum(bool(t["drawing_id_sha256"]) and not t.get("prior_number") for t in refs) == 68
    owner = [t for t in refs if t.get("highways")]
    assert len(owner) == 11 and not any(t["as_built"] for t in owner)
    # A repeated page in a different PDF is still a repeat. A different
    # revision can be scored on its own, but is outside the new numbers.
    duplicate = targets["ext-s32-0@2"]
    duplicate["revision_sha256"] = eligible["owner-6-8@26"]["revision_sha256"]
    with pytest.raises(ValueError, match="Unmatched repeated sheet"):
        compare.verify_release(spec, scan.INDEPENDENT)


def test_first_use_files_pinned_before_final_replays():
    seen = set()
    for manifest, pages, files, images, pairs, positive, stamps, locations in (
        (scan.SUPPLEMENT, 122, 44, 23, 97, 22, 3, 101),
        (scan.TRANSFER, 32, 12, 16, 18, 27, 20, 0),
    ):
        spec = compare.read(manifest)
        compare.verify_release(spec, manifest)
        hashes = {f["sha256"] for f in spec["files"].values()}
        assert len(hashes) == len(spec["files"]) == files
        assert not seen.intersection(hashes)
        seen.update(hashes)
        rows = spec["targets"]
        assert len(rows) == pages
        assert not any(t.get("non_drawing") or t.get("duplicate_of") for t in rows.values())
        assert sum(not t["text_layer"] for t in rows.values()) == images
        assert sum(t["as_built"] for t in rows.values()) == positive
        assert (
            sum(bool(t["drawing_id_sha256"] and t["revision_sha256"]) for t in rows.values())
            == pairs
        )
        assert (
            sum(any(m["kind"] in {"stamp", "watermark"} for m in t["marks"]) for t in rows.values())
            == stamps
        )
        assert sum(len(t["dimensions"]) for t in rows.values()) == locations
        sizes = compare.raster_sizes(manifest)
        assert sizes.keys() == rows.keys()
        assert all(max(size) == 4200 and min(size) > 0 for size in sizes.values())
        for key, ref in rows.items():
            rotated = scan.rotated_targets(ref, sizes[key])
            for mark in [*rotated["dimensions"], *rotated["marks"]]:
                assert all(0 <= coordinate <= 1000 for coordinate in mark["centre"])
    uk = compare.read(scan.SUPPLEMENT)
    uk_rows = uk["targets"]
    owner = [t for t in uk_rows.values() if t.get("highways")]
    assert len(owner) == 36 and not any(t["as_built"] for t in owner)
    assert sum(len(t["dimensions"]) for t in owner) == 45
    assert sum(bool(t.get("unselected_option")) for t in uk_rows.values()) == 25
    assert not any(t["as_built"] for t in uk_rows.values() if t.get("unselected_option"))
    assert compare.file_counts(uk, uk_rows) == {
        "source_files": 44,
        "stamp_files": 3,
        "target_files": 10,
    }
    transfer = compare.read(scan.TRANSFER)
    assert compare.file_counts(transfer, transfer["targets"])["stamp_files"] == 9
    key = next(iter(transfer["files"]))
    transfer["files"][key]["url"] = next(iter(uk["files"].values()))["url"]
    with pytest.raises(ValueError, match="Repeated or unknown page"):
        compare.verify_release(transfer, scan.TRANSFER)


def test_stamp_follow_up_distinguishes_familiar_files_and_new_pages():
    spec = compare.read(scan.STAMPS)
    compare.verify_release(spec, scan.STAMPS)
    refs = spec["targets"]
    assert len(refs) == 42
    assert len(spec["files"]) == 24
    assert compare.raster_sizes(scan.STAMPS).keys() == refs.keys()
    for subset, pages, files, positive, marks in ((False, 13, 10, 9, 1), (True, 29, 14, 28, 27)):
        group = {k: v for k, v in refs.items() if bool(v.get("prior_file")) == subset}
        assert len(group) == pages
        assert compare.file_counts(spec, group)["source_files"] == files
        assert sum(t["as_built"] for t in group.values()) == positive
        assert (
            sum(
                any(m["kind"] in {"stamp", "watermark"} for m in t["marks"]) for t in group.values()
            )
            == marks
        )
    assert compare.file_counts(spec, refs)["stamp_files"] == 13
    assert sum(bool(t.get("rounded_box")) for t in refs.values()) == 10
    assert sum(bool(t.get("negative_film")) for t in refs.values()) == 2
    # A new link does not make a previously tested page independent.
    spec["files"]["s5-a2"]["pages"].append(8)
    refs["s5-a2@8"] = deepcopy(refs["s5-a2@7"])
    with pytest.raises(ValueError, match="Repeated or unknown page"):
        compare.verify_release(spec, scan.STAMPS)


def test_post_hoc_status_check_preserves_the_locked_labels_and_outcomes():
    refs = compare.read(scan.FIELD)["targets"]
    unchanged = deepcopy(refs)
    old, new = (
        compare.receipt("scan-field", version)["sets"]["field"]["rows"]
        for version in ("before", compare.FINAL)
    )
    frozen = compare.compare(old, new)
    review = compare.compare(compare.reviewed_field(old, refs), compare.reviewed_field(new, refs))
    assert unchanged == refs and frozen == compare.compare(old, new)
    assert frozen["as_built"]["eligible"] == 25 and frozen["stamp_pages"] == 5
    assert review["as_built"]["eligible"] == 27 and review["stamp_pages"] == 6
    assert review["as_built"]["spurious"] == [0, 0]
    assert review["as_built"]["after"] == 14
    assert review["observations"][1]["stamp_hits"] == 5
    assert frozen["pair"] == review["pair"]


def test_repeat_counts_a_new_stop_and_a_recovery_separately():
    row = {"sha256": "f" * 64, "score": {"as_built": "negative"}}
    held = dict(row, status="partial", queries=["document_mismatch"])
    both = dict(row, status="stopped", queries=[])
    original = {"a": both, "b": dict(held, queries=[]), "c": dict(held, status="stopped")}
    second = {"a": held, "b": both, "c": dict(held, queries=[])}
    assert compare.stop_counts(original, second) == {
        "affected_inputs": 3,
        "extraction": {"initial_stops": 2, "repeated_stops": 0, "new_stops": 1},
        "assurance": {"initial_stops": 2, "repeated_stops": 1, "new_stops": 1},
    }
    second.pop("b")
    with pytest.raises(ValueError, match="Different case labels"):
        compare.stop_counts(original, second)


def test_diagnostic_reuses_only_matching_input_bytes(monkeypatch, tmp_path):
    case = "stamps"
    key = "s5-a2@7"
    calls = []

    def fake_iter(spec, *args, **kwargs):
        calls.extend(spec["files"])
        yield "s5-a2", b"PDF"

    def fake_pages(case, info, targets, data):
        assert len(targets) == 1 and targets[0][0] == key
        yield key, b"page", targets[0][1]

    monkeypatch.setattr(scan.nh, "iter_inputs", fake_iter)
    monkeypatch.setattr(scan.check, "_sheets_in_file", fake_pages)
    previous = {key: {"sha256": scan.nh.digest(b"page")}}
    assert list(retry.inputs(case, previous, tmp_path, False))[0][:2] == (key, b"page")
    assert calls == ["s5-a2"]
    previous[key]["sha256"] = "f" * 64
    with pytest.raises(ValueError, match="Input changed"):
        list(retry.inputs(case, previous, tmp_path, False))


def test_highway_copies_keep_all_titles_and_distinguish_suffix_from_visible_wording():
    spec = compare.read(scan.HIGHWAYS)
    compare.verify_highway_targets(spec)
    targets = spec["targets"]
    assert len(targets) == 16
    assert sum(bool(t["marks"]) for t in targets.values()) == 6
    assert sum(m["kind"] == "stamp" for t in targets.values() for m in t["marks"]) == 3
    assert sum(len(t["dimensions"]) for t in targets.values()) == 11
    suffix = targets["a34-665"]
    assert suffix["drawing_id"].endswith("/AB") and suffix["suffix_only"]
    assert not suffix["as_built"] and not suffix["marks"]
    suffix["as_built"] = True
    with pytest.raises(ValueError, match="highway target"):
        compare.verify_highway_targets(spec)


def test_visual_review_binds_every_returned_figure_and_flags_uncertainty():
    row = observed(reading(), reading(bbox=[42, 63, 96, 87], value_mm="2450"))
    rows = {"a@1": row, "a@2": observed()}
    digest = scan.nh.digest(
        json.dumps(row["readings"], sort_keys=True, separators=(",", ":")).encode()
    )
    review = {
        "pages": {"a@1": {"sha256": digest, "observations": 2, "exceptions": {"1": "unclear"}}}
    }
    assert compare.verify_figure_review(rows, review) == {
        "pages": 1,
        "files": 1,
        "readings": 2,
        "supported": 1,
        "off_panel": 1,
        "ocr": 2,
        "exceptions": {"unclear": 1},
    }
    with pytest.raises(ValueError, match="all pages"):
        compare.verify_figure_review(rows, {"pages": {}})
    with pytest.raises(ValueError, match="figures changed"):
        compare.verify_figure_review({"a@1": dict(row, readings=row["readings"][::-1])}, review)
    review["pages"]["a@1"]["exceptions"]["2"] = "kind"
    with pytest.raises(ValueError, match="Unknown reading"):
        compare.verify_figure_review(rows, review)


def test_structural_pages_are_new_scans_and_credit_amendments_separately():
    spec = compare.read(scan.STRUCTURES)
    compare.verify_release(spec, scan.STRUCTURES)
    targets = spec["targets"]
    assert len(spec["files"]) == 5 and len(targets) == 32
    assert all(t["related_scheme"] and not t["text_layer"] for t in targets.values())
    assert len({t["drawing_id_sha256"] for t in targets.values()}) == 32
    assert sum(bool(t["revision_sha256"]) for t in targets.values()) == 26
    assert all(not t.get("prior_number") for t in targets.values())
    positive = {k for k, t in targets.items() if t["as_built"]}
    assert len(positive) == 20
    assert {k.split("@")[0] for k in positive} == {"str-942"}
    assert {p["kind"] for t in targets.values() for p in t["marks"]} == {"revision"}
    assert sum(len(t["dimensions"]) for t in targets.values()) == 15
    assert all(max(s) == 4200 for s in compare.raster_sizes(scan.STRUCTURES).values())


def test_published_comparison_runs_offline_and_keeps_copies_separate():
    report = compare.run()
    reader = compare.FINAL
    assert report["controls"]["width_checks"] == 10
    for case in scan.STRUCTURE_SETS:
        result = report[f"{case}/{reader}"]
        assert result["sheets"] == 32 and result["stamp_pages"] == 0
        assert result["targets"] == 15 and result["as_built"]["eligible"] == 20
        assert result["pair"]["eligible"] == 26
    assert report[f"structures-as_constructed/{reader}"]["sheets"] == 20
    for tag in ("", "_mono", "_faded", "_degraded"):
        contractor = report[f"highways-contractor{tag}/{reader}"]
        assert contractor["stamp_pages"] == 18
        assert [row["stamp_hits"] for row in contractor["observations"]] == [1, 18]
        assert contractor["observations"][1]["qualified_records"] == 18
        assert contractor["pair"]["after"] == (0 if tag else 17)
        swinford = report[f"highways-swinford{tag}/{reader}"]
        assert swinford["stamp_pages"] == 4
        assert swinford["observations"][1]["oval_hints_located"] == (3 if tag else 4)
        assert swinford["observations"][1]["stamp_hits"] == 0
    for key in scan.HIGHWAY_SETS:
        score = report[f"{key}/{reader}"]
        assert score["sheets"] == 16 and score["pair"]["eligible"] == 13
        assert score["targets"] == 11
        assert score["stamp_pages"] == 3
        audit = score["visual_audit"]
        assert audit["readings"] == audit["ocr"] == audit["supported"]
        assert audit["readings"] == (12 if key == "highways" else 5)
        assert score["as_built"]["eligible"] == 6
    assert report[f"independent/{reader}"]["sheets"] == 74
    assert report[f"independent-no-prior-number/{reader}"]["sheets"] == 73
    assert report[f"independent-new-number/{reader}"]["sheets"] == 68
    assert report[f"independent-no-known-overlap/{reader}"]["sheets"] == 61
    assert report[f"independent-issue_box/{reader}"]["stamp_pages"] == 13
    assert report[f"independent-per-file/{reader}"]["sheets"] == 22
    assert all(report[f"{group}/{reader}"]["sheets"] == 98 for group in scan.HOLDBACK_SETS)
    assert all(report[f"{group}/{reader}"]["sheets"] == 89 for group in scan.FIELD_SETS)
    assert all(report[f"{group}/{reader}"]["sheets"] == 122 for group in scan.SUPPLEMENT_SETS)
    assert all(report[f"{group}/{reader}"]["sheets"] == 32 for group in scan.TRANSFER_SETS)
    assert report[f"supplement-highways/{reader}"]["targets"] == 45
    assert report[f"supplement-no-known-overlap/{reader}"]["sheets"] == 104
    assert report[f"supplement-per-file/{reader}"]["sheets"] == 44
    methods = report[f"supplement/{reader}"]["observations"][1]["correct_methods"]
    assert methods == {"pair": {"layout": 56}, "as_built": {"layout": 6, "ocr": 1}}
    assert report[f"supplement/{reader}"]["visual_audit"] == {
        "pages": 7,
        "files": 3,
        "readings": 31,
        "supported": 31,
        "off_panel": 23,
        "ocr": 0,
        "exceptions": {},
    }
    assert report[f"transfer-image-only-stamps/{reader}"]["stamp_pages"] == 8
    assert report[f"transfer-limited_scope/{reader}"]["sheets"] == 11
    assert all(report[f"{group}/{reader}"]["stamp_pages"] == 28 for group in scan.STAMP_SETS)
    assert report[f"stamps-other-boxes/{reader}"]["stamp_pages"] == 14
    assert report[f"stamps-rounded_box/{reader}"]["stamp_pages"] == 10
    assert report[f"stamps-watermark/{reader}"]["stamp_pages"] == 4


@pytest.mark.parametrize("reader", ["before", compare.FINAL])
def test_serial_diagnostics_cover_every_stopped_input_without_replacing_it(reader):
    receipt = compare.read(compare.PUBLIC / f"scan-retry-{reader}-2026-12-26.json")
    stats = compare.verify_retries(receipt, reader)
    assert all(
        summary["affected_inputs"] == len(receipt["sets"][case]) for case, summary in stats.items()
    )
    assert all(
        0 <= summary[stage]["repeated_stops"] <= summary[stage]["initial_stops"]
        for summary in stats.values()
        for stage in ("extraction", "assurance")
    )
    extra = dict(receipt, sets={**receipt["sets"], "extra": {}})
    with pytest.raises(ValueError, match="Different stopped cases"):
        compare.verify_retries(extra, reader)
