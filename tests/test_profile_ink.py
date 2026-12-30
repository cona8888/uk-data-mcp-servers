"""Synthetic highway sections, dimension chains and scanned title cells."""

from dataclasses import replace

import numpy as np
import pytest
from PIL import Image, ImageDraw
from test_bridge_fields import centred
from test_dimensions import line

from uk_data_mcp.assurance import (
    pavement_layers,
    profile_ink,
    profile_lines,
    profile_vertical,
    road_profiles,
    serial_cells,
    sheet_reference,
    stamps,
)
from uk_data_mcp.assurance.section_chains import Rule


def ink(text, x, y, h=4, score=94):
    return replace(centred(text, x, y, h), confidence=score)


def pair():
    return [
        centred("SECTION", 100, 70),
        centred("7.3m", 100, 100),
        centred("CARRIAGEWAY", 100, 106),
        centred("1.5m", 180, 100),
        centred("VERGE", 180, 106),
    ]


def test_section_keeps_printed_units_and_both_locations():
    words = pair()
    first, second = road_profiles.read(words)
    assert first["value_mm"] == "7300" and second["value_mm"] == "1500"
    assert first["printed_unit"] == "m" and first["method"] == "layout"
    assert first["bbox"] != first["label_bbox"]
    assert list(road_profiles.read(words[1:])) == []
    assert list(road_profiles.read(words[:-2])) == []
    words[-1] = replace(words[-1], confidence=90)
    assert list(road_profiles.read(words))[-1]["method"] == "ocr"


@pytest.mark.parametrize(
    "extra", ["min.", "VARIES", "TBC", "nominal", "to", "1.2m-", "±", "≈", "mm", "AOD"]
)
def test_modifiers_stop_compact_width(extra):
    seq = pair()
    w = seq[1]
    assert list(road_profiles.read(seq + [centred(extra, w.left - len(extra) - 1, w.cy)])) == []


def chain():
    a = [centred("SECTIONS", 100, 60)]
    for x in (250, 400):
        a.extend([centred("CARRIAGEWAY", x, 168, 5), centred("7.0m", x, 100, 5)])
        for shift in (-50, 50):
            a.extend([centred("HS", x + shift, 161, 5), centred("1.0m", x + shift, 100, 5)])
    return a + [centred("CR", 325, 161, 5), centred("2.5m", 325, 100, 5)]


def test_section_never_fabricates_a_missing_strip_or_sums_the_width():
    words = chain()
    found = list(road_profiles.read(words))
    assert len(found) == 7
    assert sorted(v["value_mm"] for v in found) == ["1000"] * 4 + ["2500", "7000", "7000"]
    outer = [v for v in words if not (v.cx == 450 and v.text == "HS")]
    results = list(road_profiles.read(outer))
    assert len(results) == 7
    assert sum("Outer section" in v["label"] for v in results) == 1
    assert not any(
        v["bbox"][0] <= 450 <= v["bbox"][2]
        for v in road_profiles.read([v for v in outer if v.cx != 450])
    )


def test_connector_is_a_check_not_a_source_of_values():
    words = [
        centred("SECTION", 100, 70),
        centred("CARRIAGEWAY", 100, 172),
        centred("6.0m", 100, 100),
        centred("3.0m", 82, 122),
        centred("3.0m", 118, 122),
    ]
    (result,) = road_profiles.read(words)
    assert result["value_mm"] == "6000"
    assert not list(road_profiles.read(words[:2] + words[3:]))
    assert not list(road_profiles.read(words[:-1] + [replace(words[-1], text="3.5m")]))


def test_ocr_requires_consistent_locations_digits_and_independent_crop():
    a = ink("1.0m", 500, 300)
    b = ink("1.0m", 500.4, 300.2, score=72)
    assert list(profile_ink._agree([a], [b], lambda _: 92))[0].confidence == 92
    for other in (
        [replace(b, text="4.0m")],
        [b, b],
        [ink("1.0m", 505, 300)],
        [replace(b, confidence=16)],
    ):
        assert not list(profile_ink._agree([a], other, lambda _: 96))
    assert not list(profile_ink._agree([a], [b], lambda _: None))
    assert not list(profile_ink._agree([a], [b], lambda _: 40))
    assert a not in profile_ink._merge([], [([a], [b, ink("MIN", 508, 300)], [a])])
    assert profile_ink._merge([replace(a, text="2.0m")], [([a], [b], [a])])[0].text == "2.0m"


def test_real_ink_is_required_on_both_sides_of_a_metric():
    fig = ink("1.0m", 500, 500)
    im = Image.new("L", (210, 64), 255)
    rect = 450, 485, 550, 515
    assert profile_ink._single(im, rect, fig) is None
    ImageDraw.Draw(im).rectangle((98, 20, 112, 40), fill=0)
    assert profile_ink._single(im, rect, fig) is not None
    assert profile_ink._single(Image.new("L", im.size, 0), rect, fig) is None
    assert profile_ink._isolate(Image.new("L", (12, 9), 0)) is None


def test_measure_needs_one_centred_dimension_line():
    fig = centred("6.5m", 350, 300)
    line = Rule(300, 400, 305)
    assert list(profile_lines._measure([fig], [line])) == [(fig, line)]
    assert not list(profile_lines._measure([fig, centred("min", 363, 300)], [line]))
    assert not list(profile_lines._measure([fig], [line, line]))
    assert not list(profile_lines._measure([fig], [Rule(302, 430, 305)]))


def test_vertical_arrowheads_constrain_inferred_orientation():
    im = Image.new("L", (4200, 106), 255)
    draw = ImageDraw.Draw(im)
    draw.line((1880, 58, 2320, 58), fill=0)
    assert not profile_vertical._tips(im, 2100)
    draw.polygon([(1880, 58), (1897, 55), (1897, 61)], fill=0)
    assert not profile_vertical._tips(im, 2100)
    draw.polygon([(2320, 58), (2303, 55), (2303, 61)], fill=0)
    a, b, _ = profile_vertical._tips(im, 2100)
    assert a < 500 < b and b - a == pytest.approx(105, abs=1)
    draw.line((2160, 58, 2180, 58), fill=255)
    assert not profile_vertical._tips(im, 2100)


def test_clearance_and_paired_height_have_distinct_captions():
    v = profile_vertical
    w = ink("5300", 408, 200)
    assert v._caption([w], 408, 200)[2] == "Vertical dimension"
    line = [w, ink("Minimum", 398, 207), ink("clearance", 417, 207)]
    clear = v._caption(line, 408, 200)
    assert clear[2] == "Minimum clearance" and v._agreement(clear, clear)
    row = [
        w,
        ink("@", 416, 200),
        ink("SECTION", 426, 200),
        ink("(5650", 410, 208),
        ink("MAX.)", 424, 208),
    ]
    h = v._caption(row, 408, 200)
    assert h[2] == "Height at section" and h[3][0].text == "(5650"
    assert not v._agreement(clear, h)
    assert not v._agreement(h, v._caption([replace(w, text="5380"), *row[1:]], 408, 200))
    assert not v._caption(row[:3] + [ink("(4100", 410, 208), row[4]], 408, 200)
    for fake in ["-", "≈", "min", "NOT", "m", "OR", "±", "1.0", "to"]:
        assert not v._caption([ink(fake, 399, 200), w], 408, 200)


def layers(*names):
    rows = [line(label, x=110, y=100 + 12 * i, height=9) for i, label in enumerate(names)]
    return list(pavement_layers.read(rows, [w for row in rows for w in row]))


def test_asphalt_lifts_must_add_up_to_explicit_course():
    a = "180mm AC 32 DENSE BASE 40/60 DES"
    items = layers(a, "(LAID IN TWO 90mm LAYERS)", "30mm SMA", "note")
    assert [v["value_mm"] for v in items] == ["180", "90", "30"]
    assert "included" in items[1]["context"]
    assert [v["value_mm"] for v in layers(a, "(LAID IN TWO 95mm LAYERS)", "30mm SMA", "note")] == [
        "180",
        "30",
    ]
    assert not layers(a, "note", "note", "note")
    assert not layers("max 150mm HRA", "150mm SMA approx", "REF 300mm", "30mm HRA")


def test_subgrade_assumption_is_retained_in_context():
    items = layers(
        "40mm HRA", "GRANULAR SUB-BASE SHW CL 800/803", "225mm (ASSUMED SUB-GRADE CBR 3.5%)", "note"
    )
    assert len(items) == 2 and "3.5%" in items[1]["context"]
    assert "assumed" in items[1]["label"]


def test_stamp_requires_words_and_current_heading():
    panel = [
        ink("Suitability", 902, 925),
        ink("&", 916, 925),
        ink("Description", 932, 925),
        ink("A6", 902, 932),
        ink("-", 909, 932),
        ink("As", 916, 932),
        ink("Built", 926, 932),
    ]
    assert stamps.suitability_description(panel)["value"] == "as-built"
    for change in (
        panel[1:],
        panel[:-2],
        panel + [ink("NOT", 911, 932)],
        panel + [ink("DRAFT", 805, 818)],
        [ink("Revision", 902, 925)] + panel[1:],
        panel[:-1] + [ink("Built", 926, 932, score=7)],
    ):
        assert stamps.suitability_description(change) is None


def test_footer_conflict_is_local_and_requires_the_same_prefix():
    code = "AA555555-XYZ-ABC-ZZ-DR-S-12345"
    fig = centred(code, 875, 952, 8)
    file = centred(code[:-1] + "6.dwg", 895, 963, 4)
    assert sheet_reference.different_file([fig, file])
    assert not sheet_reference.different_file([fig, replace(file, text=code + ".dwg")])
    assert not sheet_reference.different_file([fig, replace(file, text="BB" + file.text[2:])])
    assert not sheet_reference.different_file([fig, centred(file.text, 895, 901, 4)])


def test_only_trim_partial_border_with_white_gap():
    mask = np.zeros((40, 100), bool)
    mask[6:20, 10:36] = True
    mask[30:32] = True
    mask[29, :48] = True
    upper = serial_cells._above_rule(mask)
    assert upper.shape == (29, 100) and upper.sum() == 364
    mask[19:30, 11:15] = True
    assert serial_cells._above_rule(mask) is None


def test_repeated_z_is_counted_from_strokes_and_low_underscores():
    img = Image.new("L", (72, 20), 0)
    pen = ImageDraw.Draw(img)
    for x in (1, 17, 47):
        pen.line([(x, 0), (x + 13, 0), (x, 17), (x + 13, 17)], fill=255, width=1)
    pen.line((31, 19, 46, 19), fill=255)
    data = np.array(img) > 127
    assert serial_cells._repeated_letter(data, 18) == "ZZ_Z"
    assert serial_cells._repeated_letter(data[:18], 18) is None
    broken = data.copy()
    broken[10:15, :15] = False
    assert serial_cells._repeated_letter(broken, 18) is None


def test_two_conflicting_serial_readings_cannot_be_repaired_by_a_vote(monkeypatch):
    readings = iter([("01010", 92), ("01018", 85), ("01010", 99)])
    monkeypatch.setattr(serial_cells, "_read", lambda *args: next(readings))
    assert serial_cells._component(np.zeros((16, 63)), 16, 6, None) is None
