"""Checks for the low-contrast chain and the portrait inspection fallback."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PIL import Image

from uk_data_mcp.assurance import dimensions, recognition
from uk_data_mcp.assurance import inspection_sketch as sketch
from uk_data_mcp.assurance import pale_plan as pale
from uk_data_mcp.assurance.title_block import Word

NOTE = dict(
    unit="mm", raw="ALL DIMENSIONS IN MM", method="ocr", confidence=90, bbox=[53, 34, 250, 48]
)


def w(text, x, y, quality=91):
    return Word(text, x, y, x + 4 * len(text), y + 7, quality)


def test_adjacent_metric_units_require_complete_decimal_and_same_baseline():
    name = w("ID=", 110, 265)
    v = w("32.5", 124, 265)
    assert sketch._adjacent_value(name, [name, v, w("mm", 142, 265)]).text == "32.5mm"
    for other in (
        [],
        [v],
        [v, w("mm", 165, 265)],
        [v, w("mm", 142, 269)],
        [v, w("m", 142, 265)],
        [w("mm", 124, 265)],
        [w("32mm", 124, 265, 60)],
        [w("±32mm", 124, 265)],
    ):
        assert sketch._adjacent_value(name, [name, *other]) is None


@pytest.mark.parametrize("outer", ["57.5mm", "29mm", "invalid", "30mm", "57.50mm"])
def test_id_needs_unique_larger_od_and_consistent_crop(monkeypatch, outer):
    rows = [w("ID=", 110, 260), w("30mm", 128, 260), w("OD=", 110, 294), w(outer, 128, 294)]
    monkeypatch.setattr(sketch, "_read", lambda *a: rows)
    pairs = iter([(rows[1], rows[0]), (w(outer.replace("50mm", "5mm"), 128, 294), rows[2])])
    monkeypatch.setattr(sketch, "_verified", lambda *a: next(pairs))
    found = list(sketch._diameters(None, None, dimensions._candidate, upright=True))
    if outer == "57.5mm":
        assert [v["value_mm"] for v in found] == ["30", "57.5"]
        assert [v["label"] for v in found] == ["Inside diameter", "Outside diameter"]
        assert all(v["unit_basis"] == "value" and v["review_required"] for v in found)
    else:
        assert not found


def test_spring_detail_preserves_original_location_and_withholds_blank_units(monkeypatch):
    image = Image.new("L", (1600, 2300), 255)
    monkeypatch.setattr(
        sketch, "_spring_lines", lambda view, edge: [(1100, 300, 1660)] if edge == "above" else []
    )
    words = [w("mm", 590, 132)]
    monkeypatch.setattr(sketch, "_read", lambda *args: words)
    monkeypatch.setattr(sketch, "_verified", lambda *args: (words[0], words[0]))

    def sizes():
        return list(sketch._spring_sizes(image, None, dimensions._candidate))

    assert not sizes()
    words[0] = w("150mm", 590, 132)
    (value,) = sizes()
    assert value["kind"] == "unassigned" and value["value_mm"] == "150"
    assert value["bbox"] == recognition._turned_box([590, 132, 610, 139], 90)
    assert value["rotate_ccw"] == 90 and value["line_bbox"] != value["bbox"]
    words.append(w("120mm", 590, 140))
    assert not sizes()


def test_plate_flags_an_inspection_observation_only(monkeypatch):
    words = [w("ROCKER", 203, 301), w("PLATE", 230, 301), w("35mm", 160, 339), w("40mm", 280, 339)]
    monkeypatch.setattr(sketch, "_read", lambda *a: words)
    values = iter(words[2:])
    monkeypatch.setattr(sketch, "_verified", lambda *args: (next(values), None))
    pair = list(sketch._plate(None, None, dimensions._candidate, upright=True, rocker=True))
    assert [v["value_mm"] for v in pair] == ["35", "40"]
    assert all(v["kind"] == "unassigned" and v["review_required"] for v in pair)
    assert not list(sketch._plate(None, None, dimensions._candidate, upright=True))
    words.pop()
    assert not list(sketch._plate(None, None, dimensions._candidate, upright=True, rocker=True))


def test_missing_portrait_header_prevents_sketch_inference(monkeypatch):
    monkeypatch.setattr(sketch.ruled_scans, "rules", lambda *a: [1, 2, 3])
    words = [w("SPRING", 620, 84), w("DIMENSIONS", 670, 84)]
    monkeypatch.setattr(sketch, "_read", lambda *a, **k: words)
    monkeypatch.setattr(sketch, "_diameters", lambda *a, **k: pytest.fail("No inspection header"))
    assert not list(sketch.sketch(Image.new("L", (1600, 2300)), None, None, upright=True))


@pytest.mark.parametrize(
    "wording",
    [
        "ALL DIMENSIONS IN M",
        "ALL DIMENSIONS IN MM EXCEPT SPANS",
        "SOME DIMENSIONS IN MM",
        "NO DIMENSIONS IN MM",
        "DO NOT SCALE",
        "ALL DIMENSIONS IN MM",
    ],
)
def test_unit_note_requires_consistent_explicit_sheet_rule(monkeypatch, wording):
    image = Image.new("L", (2400, 1700))
    monkeypatch.setattr(pale, "_notes", lambda image: [(110, 80, 410, 97)])
    monkeypatch.setattr(pale.notes, "_reading", lambda *a: (wording, 96))
    monkeypatch.setattr(recognition, "tess_words", lambda *a: [])
    result = pale._unit(image, None)
    if wording == "ALL DIMENSIONS IN MM":
        assert result["unit"] == "mm" and result["raw"] == wording
        monkeypatch.setattr(dimensions, "unit_notes", lambda *a: [{"unit": "m"}])
        assert pale._unit(image, None) is None
    else:
        assert result is None


def test_arrow_row_requires_three_adjacent_pairs(monkeypatch):
    image = Image.new("L", (2400, 1700))
    monkeypatch.setattr(pale.line, "strokes", lambda im: [(325, 50, 1750)])
    segments = [(325, 140, 458), (325, 461, 715)]
    monkeypatch.setattr(pale.line, "arrows", lambda *a: segments)
    assert not list(pale._rows(image))
    segments.append((325, 750, 994))
    assert not list(pale._rows(image))
    segments[-1] = (325, 717, 994)
    assert list(pale._rows(image)) == [(325, [(140, 458), (461, 715), (717, 994)])]


@pytest.mark.parametrize("change", ["extra_digit", "decimal", "partial", "caption", "ok"])
def test_faint_chain_requires_repeated_reads_and_corroborating_raw_crop(monkeypatch, change):
    image = Image.new("L", (2400, 1700), 255)
    rows = [(325, [(140, 458), (461, 715), (717, 994)])]
    monkeypatch.setattr(pale, "_rows", lambda im: rows)
    monkeypatch.setattr(
        pale.line,
        "caption",
        lambda im, y, x, r: (x + 89, y - 20, x + 121, y - 6) if x != 717 else None,
    )
    monkeypatch.setattr(pale.line, "votes", lambda *a: [("3400", 92)] * 3)
    monkeypatch.setattr(pale.line, "punctuation", lambda *a: change != "decimal")
    monkeypatch.setattr(
        pale,
        "_verify_number",
        lambda image, api, box: (
            "13400" if change == "extra_digit" else "3400",
            67 if change == "partial" and box[0] > 400 else 90,
        ),
    )
    monkeypatch.setattr(
        pale.notes, "_reading", lambda *a: ("MIN SPAN 1" if change == "caption" else "SPAN 1", 90)
    )
    result = list(pale._read_chain(image, None, NOTE, dimensions._candidate))
    if change in ("ok", "caption"):
        assert len(result) == 2
        assert all(f["kind"] == ("span" if change == "ok" else "unassigned") for f in result)
        assert all(f["unit_note"] == NOTE and f["review_required"] for f in result)
        assert result[0]["bbox"] != result[1]["bbox"]
    else:
        assert not result


def test_landscape_fallback_does_not_render_mismatched_or_excessive_images():
    page = SimpleNamespace(get_size=lambda: (860, 600))
    for w, h in [(900, 675), (6200, 4800), (3000, 1950), (1700, 2100)]:
        assert not list(pale.read(page, w, h, None, None))


def test_two_headings_cannot_claim_the_same_inspection_value(monkeypatch):
    monkeypatch.setattr(sketch.ruled_scans, "rules", lambda *a: [1, 2, 3])
    heading = "INSPECTION DEPARTMENT EXPANSION JOINT RECORD DIMENSIONAL CHECKS"
    monkeypatch.setattr(sketch, "_read", lambda *a, **k: [w(t, 620, 80) for t in heading.split()])
    monkeypatch.setattr(
        sketch,
        "_plate",
        lambda *a, **k: [{"bbox": [102, 300, 123, 308]}, {"bbox": [167, 300, 189, 308]}],
    )
    assert not list(sketch.sketch(Image.new("L", (1600, 2300)), None, None, upright=True))
