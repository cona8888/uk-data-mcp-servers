"""Only corroborated, review-only readings from small diagrams in the archive tool."""

from copy import deepcopy

import pytest
from PIL import Image, ImageDraw

from scripts import check_archive_marks as marks
from scripts import check_bridge_insets as bench
from uk_data_mcp import _report_insets as ins
from uk_data_mcp.assurance.title_block import Word

REF = "77/NR/2914/21/003"
AREA = (130, 120, 920, 900)


def fake_ocr(monkeypatch, runs):
    answers = iter(runs)
    monkeypatch.setattr(ins.ocr, "tess_words", lambda *_args: next(answers))


def test_reference_requires_two_prints_and_a_heading(monkeypatch):
    assert ins._codes(f"{REF}\n{REF}") == REF
    for text in [REF, f"{REF} {REF} {REF}", f"{REF} {REF}X", f"prefix-{REF} {REF}"]:
        assert ins._codes(text) is None
    monkeypatch.setattr(ins.ocr, "region", lambda *_: Image.new("L", (40, 36)))
    head = [Word("Drawing", 789, 38, 826, 45, 96), Word("Number", 830, 38, 860, 45, 96)]
    first = Word(REF, 844, 62, 927, 71, 90)
    last = Word(REF, 838, 955, 894, 961, 91)
    other = Word(REF + "0", 820, 944, 904, 954, 94)
    for a, b in [([first], [last]), (head + [first], [other]), (head + [first], [last, other])]:
        fake_ocr(monkeypatch, [a, b])
        assert ins._reference(None, None, REF) is None
    fake_ocr(monkeypatch, [head + [first], [last]])
    saved = ins._reference(None, None, REF)
    assert saved["source_text"] == REF and saved["method"] == "repeated_number"
    assert saved["bbox"] == [844, 62, 927, 71]
    assert saved["repeat_bbox"] == [838, 955, 894, 961]


def test_caption_requires_matching_words_and_locations(monkeypatch):
    lead = Word("ASH", 540, 608, 580, 622, 93)
    bridge = Word("BRIDGE", 591, 609, 663, 623, 95)
    original = [lead, bridge]
    with Image.new("L", (920, 660), 255) as im:
        for other in [
            [],
            [bridge],
            [Word("FIR", 540, 608, 580, 622, 94), bridge],
            [Word("ASH", 540, 608, 580, 622, 70), bridge],
            [Word("ASH", 540, 628, 580, 642, 93), Word("BRIDGE", 591, 629, 663, 643, 95)],
        ]:
            fake_ocr(monkeypatch, [original, other])
            assert ins._caption(im, None, AREA) is None
        fake_ocr(monkeypatch, [original, original])
        record = ins._caption(im, None, AREA)
        assert record["source_text"] == "ASH BRIDGE"
        assert record["bbox"] == ins._map(AREA, im.size, (540, 608, 663, 623))
        assert "drawing_id" not in record and "revision" not in record


def test_report_to_page_and_rotated_coordinates():
    assert ins._map(AREA, (100, 80), (10, 8, 20, 40)) == [209, 198, 288, 510]
    assert ins._map(AREA, (100, 80), (40, 10, 72, 20), clockwise=True) == [209, 198, 288, 510]
    for box in [(10, -2, 20, 5), (5, 7, 4, 8), (74, 22, 81, 39)]:
        with pytest.raises(ValueError):
            ins._map(AREA, (100, 80), box, True)


def test_portrait_inset_offers_corners_without_claiming_an_orientation(monkeypatch):
    monkeypatch.setattr(ins, "_render", lambda *_: Image.new("L", (650, 900)))
    result = {"issues": []}
    ins._scan(None, None, result, (AREA, (), (650, 900)))
    assert result.keys() == {"inset", "issues"}
    assert result["issues"] == ["check_orientation"]
    corners = result["inset"]["corners"]
    assert [c["rotate_ccw"] for c in corners] == [270, 90]
    for corner in corners:
        x, y, r, b = corner["bbox"]
        assert 0 <= x < r <= 1000 and 0 <= y < b <= 1000
        assert (r - x + 6) * (b - y + 6) < 120_000


def test_width_rejects_missing_units_missing_dot_and_disagreement(monkeypatch):
    with Image.new("L", (230, 120), 255) as im:
        value = Word("1.40m", 43, 43, 72, 50, 97)
        wide = Word("wide", 75, 43, 104, 50, 93)
        pair = [value, wide]
        args = im, im, None, AREA, False, (28, 51, 201)
        for rejected in ["40m", "1.40", "1.40mm", "1,40m", "01.40m", "-1.40m", "0.00m"]:
            fake_ocr(monkeypatch, [[Word(rejected, 43, 43, 72, 50, 97), wide]])
            assert ins._width(*args) is None
        fake_ocr(monkeypatch, [pair] * 3)
        assert ins._width(*args) is None  # No ink at the decimal point.
        monkeypatch.setattr(ins, "_dot", lambda *a: True)
        for other in [
            [Word("1.46m", 43, 43, 72, 50, 97), wide],
            [Word("1.40m", 43, 43, 72, 50, 68), wide],
            [value, Word("long", 75, 43, 104, 50, 93)],
            [value, Word("wide", 75, 43, 119, 50, 93)],
        ]:
            fake_ocr(monkeypatch, [pair, pair, other])
            assert ins._width(*args) is None
        fake_ocr(monkeypatch, [pair] * 3)
        found = ins._width(*args)
        assert found["source_text"] == "1.40m wide"
        assert found["label_bbox"][2] > found["bbox"][2]
        assert not ({"width", "fields", "value_mm"} & found.keys())


def test_decimal_must_be_separate_at_the_correct_position():
    with Image.new("L", (30, 18), 255) as im:
        draw = ImageDraw.Draw(im)
        for x in (0, 12, 22):
            draw.rectangle((x, 0, x + 5, 17), fill=0)
        box = (0, 0, 30, 18)
        assert not ins._dot(im, box, "3.0m")
        draw.rectangle((8, 15, 9, 17), fill=0)
        assert ins._dot(im, box, "3.0m")
        assert not ins._dot(im, box, "30.m")


def test_score_records_only_one_hit_per_reference():
    ref = {"dimensions": [{"kind": "width", "centre": [51, 360], "value_mm": "3000"}]}
    lead = {
        "source_text": "3.0m wide",
        "bbox": [48, 351, 56, 367],
        "label_bbox": [48, 320, 57, 367],
    }
    result = {
        "kind": "archive_marks",
        "sha256": "sheet",
        "review_required": True,
        "status": "partial",
        "issues": [],
        "printed_leads": [lead, lead],
    }
    row = marks.score(result, ref, "sheet")
    assert [x["matched_index"] for x in row["widths"]] == [0, None]
    assert "source_text" not in str(row)
    with pytest.raises(ValueError):
        marks.score({**result, "dimensions": []}, ref, "sheet")


def test_fixed_pages_and_ungraded_fields():
    spec = bench.manifest()
    assert len(spec["targets"]) == 8
    assert sum(len(t["dimensions"]) for t in spec["targets"].values()) == 9
    row = {
        "sha256": "a",
        "status": "partial",
        "readings": [],
        "targets": [],
        "queries": ["review"],
        "score": {"drawing_id": "spurious", "revision": "blank", "as_built": "negative"},
    }
    expected = {"targets": {"demo": {"sheet_sha256": "a", "ungraded": ["drawing_id"]}}}
    run = {"demo": deepcopy(row)}
    assert bench.grade(run, expected)["titles"]["drawing_id"] == {}
    assert run["demo"]["ungraded_candidates"] == ["drawing_id"]
    with pytest.raises(ValueError):
        bench.grade({}, expected)
    with pytest.raises(ValueError):
        bench.grade({"demo": {**row, "sha256": "b"}}, expected)


def test_railway_sample_keeps_surveys_and_individual_figures_separate():
    spec = bench.manifest(rail=True)
    assert len(spec["files"]) == 5
    drawings = [r for r in spec["targets"].values() if r["dimensions"]]
    assert len(drawings) == 7
    assert len(spec["targets"]) == 19
    assert sum(len(r["dimensions"]) for r in drawings) == 44
    assert all(
        d["kind"] == "unassigned" and d["value_mm"].isdecimal()
        for r in drawings
        for d in r["dimensions"]
    )
    renders = {
        r["render_sha256"]
        for source in (spec, bench.manifest())
        for r in source["targets"].values()
    }
    assert len(renders) == 27


def test_archive_records_keep_repeat_plans_apart_from_different_drawings():
    refs = bench.manifest(records=True)["targets"]
    assert len(refs) == len({row["sheet_sha256"] for row in refs.values()}) == 36
    assert len({row["render_sha256"] for row in refs.values()}) == 36
    assert {row["duplicate_of"] for row in refs.values() if row.get("duplicate_of")} == {
        "nz43a@91",
        "nz43b@72",
    }
    for group, counts in {
        "uk": (14, 2, 0),
        "nz_imperial": (7, 0, 3),
        "nz_duplicate": (1, 0, 1),
        "nz_metric": (2, 5, 0),
        "nz_plan": (1, 7, 1),
        "nz_annotations": (11, 77, 11),
    }.items():
        rows = [r for r in refs.values() if r["group"] == group]
        assert (
            len(rows),
            sum(len(r["dimensions"]) for r in rows),
            sum(len(r["marks"]) for r in rows),
        ) == counts
        assert all(r["as_built"] is bool(r["marks"]) for r in rows)
        assert all(
            bool(r.get("duplicate_of")) == (group in {"nz_duplicate", "nz_annotations"})
            for r in rows
        )
    with pytest.raises(ValueError, match="Select one sample"):
        bench.manifest(records=True, figures=True)
