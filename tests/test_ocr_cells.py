"""Synthetic cross-sections, component grids and isolated record wording."""

import base64
import io
from dataclasses import replace

import pytest
from PIL import Image, ImageDraw
from test_dimensions import line

from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance import stamps
from uk_data_mcp.assurance.title_block import Word, anchors, wide_footer


def cell(text, x, y, w=23, h=6, score=95):
    return Word(text, x, y, x + w, y + h, score)


def test_revision_requires_grid_and_aligned_cell(monkeypatch):
    ws = [
        cell("Drawing", 836, 903),
        cell("Number", 862, 903),
        cell("Project", 841, 915),
        cell("Originator", 874, 915),
        cell("Volume", 910, 915),
        cell("Location", 841, 951),
        cell("Number", 910, 952),
        cell("Revision", 955, 931),
        cell("C04", 958, 945, 16),
    ]
    assert rec._component_revision(ws)["value"] == "C04"
    assert rec._component_revision(ws + [cell("P02", 957, 944)]) is None
    assert rec._component_revision(ws[:3] + ws[4:]) is None
    assert rec._component_revision(ws[:-1] + [replace(ws[-1], confidence=78)]) is None
    monkeypatch.setattr(rec, "_upright", lambda *args: None)
    monkeypatch.setattr(rec, "tess_words", lambda *args: ws)
    assert rec._sideways_revision(None, None, 270, ws)["value"] == "C04"
    assert rec._sideways_revision(None, None, 270, ws[:-1]) is None
    assert rec._sideways_revision(None, None, 270, ws[:-1] + [replace(ws[-1], text="C05")]) is None


def test_wide_footer_needs_one_central_number_and_scale():
    ws = line("Drawing No.", x=230, y=903, height=6) + line("Revision", x=750, y=903, height=6)
    ws += line("Scale", x=905, y=903, height=6)
    ws += line("BH-S1-0086", x=470, y=918) + line("F2", x=798, y=918)
    assert [h["value"] for h in wide_footer(ws)] == ["BH-S1-0086", "F2"]
    assert not wide_footer(ws[:-1])
    assert not wide_footer(ws + [cell("BH-S1-2303", 660, 917)])
    assert not wide_footer(ws[:3] + ws[4:])


@pytest.mark.parametrize("ref", ["Refer to", "see", "shown on", "from", "related"])
def test_reference_is_not_a_drawing_number_heading(ref):
    words = line(f"{ref} drawing no. YH-1887", x=710, y=940)
    assert not anchors(words)[0]


def test_compact_classification_excludes_qualifiers_and_listed_options():
    ws = [
        cell("Classification", 875, 942, 24, 2),
        cell("Paper", 932, 942, 12, 2),
        cell("Revision", 963, 954, 12, 2),
        cell("AS", 892, 947, 6, 4),
        cell("BUILT", 900, 947, 16, 4),
    ]
    h = stamps.classification(ws)
    assert h["value"] == "as-built" and h["bbox"] == [892, 947, 916, 951]
    assert not stamps.classification(ws[1:])
    assert not stamps.classification(ws + [cell("Not", 881, 947, 9, 4)])
    assert not stamps.classification(ws + [cell("DRAFT", 917, 947, 13, 4)])
    assert not stamps.classification(ws + [cell("VOID", 855, 920, 18)])
    assert not stamps.classification(ws[:-1] + [replace(ws[-1], confidence=67)])


def test_stacked_drawing_title_cannot_include_a_request_or_negation():
    ws = line("Drawing Title", x=422, y=888, height=5, score=91)
    ws += line("As built", x=453, y=901, height=11, score=90)
    ws += line("Drawing", x=453, y=923, height=11, score=92)
    assert stamps.stacked_title(ws)["source_text"] == "As built"
    for words in [
        ws[:-1],
        ws + line("Required", x=453, y=938),
        ws + line("NOT", x=433, y=901),
        ws + line("for approval", x=493, y=923),
        ws + line("sample", x=490, y=901),
    ]:
        assert not stamps.stacked_title(words)


def test_outlined_title_must_have_number_and_issue_context(monkeypatch):
    ws = [
        cell("Drawing", 725, 895),
        cell("Title", 725, 905),
        cell("AS", 769, 903, 9, 10),
        cell("BUILT", 781, 903, 23, 10),
        cell("Drawing", 860, 936),
        cell("Number", 860, 947),
    ]
    assert stamps.outlined_title(ws)["value"] == "as-built"
    assert not stamps.outlined_title(ws[:-1])
    assert not stamps.outlined_title(ws + [cell("DRAFT", 745, 883)])
    assert not stamps.outlined_title(ws + [cell("REQUIRED", 806, 903)])
    monkeypatch.setattr(rec, "region", lambda *args: None)

    def read(*args):
        return ws + [cell("DRAFT", 770, 828)]

    monkeypatch.setattr(rec, "tess_words", read)
    warnings = []
    assert rec._repeated_mark(None, None, (), (3000, 4000), stamps.outlined_title, warnings)
    assert "check_draft_text" in warnings
    changed = iter((ws, [replace(w, left=w.left + 10, right=w.right + 10) for w in ws]))
    monkeypatch.setattr(rec, "tess_words", lambda *args: next(changed))
    assert not rec._repeated_mark(None, None, (), (3000, 4000), stamps.outlined_title, [])


def test_lower_notes_require_two_matching_reads(monkeypatch):
    monkeypatch.setattr(rec, "_upright", lambda *args: Image.new("L", (5, 10)))
    mm = line("All dimensions shown are in mm", score=92)
    m = line("All dimensions given in metres", score=95)
    for other, result in [(mm, ["mm"]), ([], []), (m, ["mm", "m"])]:
        calls = iter((mm, other))
        monkeypatch.setattr(rec, "tess_words", lambda *args: next(calls))
        assert [n["unit"] for n in rec._lower_units(None, None, 0)] == result


def test_tight_witness_crop_does_not_override_conflict(monkeypatch):
    monkeypatch.setattr(rec, "_upright", lambda *args: None)
    monkeypatch.setattr(rec, "_figure_words", lambda *args: [])
    [note] = dim.unit_notes(line("Dimensions in millimetres", score=95), "ocr")
    w = cell("1230", 518, 63, 14, 6)
    args = (None, None, 525, 72, 0, note, [500, 72, 550, 72])
    for other, ok in [
        ([w], True),
        ([replace(w, text="1236")], False),
        ([w, cell("*", 533, 64, 3, 3)], False),
        ([replace(w, right=546)], False),
    ]:
        crops = iter(([w], other))
        monkeypatch.setattr(rec, "tess_words", lambda *args: next(crops))
        result = rec._check_figure(*args)
        assert bool(result) == ok
        if ok:
            assert result["kind"] == "unassigned" and result["value_mm"] == "1230"
    seen = iter(([w], [replace(w, text="1238")]))
    monkeypatch.setattr(rec, "_figure_words", lambda *args: next(seen))
    assert rec._check_figure(*args) is None
    for text in ("MIN", "1230*", "12.30", "±10"):
        monkeypatch.setattr(rec, "_figure_words", lambda *args: [cell(text, 500, 63, 14, 6)])
        assert rec._check_figure(*args) is None


def test_offset_text_layer_keeps_original_box_and_never_overwrites_number(monkeypatch):
    original = cell("450mm", 210, 770, 20, 8, None)
    entry = {
        "raw": "450mm",
        "bbox": [210, 770, 230, 778],
        "label_bbox": [68, 770, 287, 778],
        "value_mm": "450",
        "method": "layout",
        "unit_basis": "value",
    }
    left, right = cell("of", 198, 770, 8, 8), cell("to", 234, 770, 8, 8)
    ws = [left, original, right]
    ink = [replace(w, left=w.left - 9, right=w.right - 9, confidence=94) for w in ws]
    monkeypatch.setattr(rec, "region", lambda *args: None)
    for second, correct in [
        (ink, True),
        (ink + [ink[1]], False),
        ([ink[0], replace(ink[1], text="480mm"), ink[2]], False),
        ([replace(ink[0], text="approximately"), *ink[1:]], False),
    ]:
        candidate = entry.copy()
        assert rec._long_notes([candidate]) == [candidate]
        passes = iter((ink, second))
        monkeypatch.setattr(rec, "tess_words", lambda *args: next(passes))
        rec._locate_ink(None, None, ws, candidate)
        assert candidate["raw"] == "450mm" and candidate["value_mm"] == "450"
        if correct:
            assert candidate["bbox"] == [201, 770, 221, 778]
            assert candidate["text_layer_bbox"] == entry["bbox"]
            assert candidate["position_method"] == "ocr" and candidate["method"] == "layout"
        else:
            assert candidate == entry


@pytest.mark.parametrize(
    ("txt", "kind", "mm"),
    [
        ("HB2 kerb with 25mm upstand", "height", "25"),
        ("Double yellow lines (50mm)", "width", "50"),
        ("Bund 1.7m high", "height", "1700"),
        ("75mm block paving", "thickness", "75"),
        ("50mm sand laying course", "thickness", "50"),
    ],
)
def test_detail_notes_do_not_report_a_clearance_or_verified_asset_size(txt, kind, mm):
    [v] = dim.labelled(line(txt), "layout")
    assert (v["kind"], v["value_mm"]) == (kind, mm)
    assert v["review_required"]
    assert not list(dim.labelled(line("Not " + txt), "layout"))


@pytest.mark.parametrize("number", ["Ø220", "300∅", "⌀850"])
def test_diameter_on_rule_needs_selectable_symbol_and_note(number):
    [note] = dim.unit_notes(line("All dimensions in mm"), "layout")
    w = cell(number, 102, 113, 16, 7, None)
    rule = [80, 123, 140, 123]
    assert dim.centre_word([w], 110, 123) == w
    result = dim.callout(w, note, rule, "layout")
    assert result["kind"] == "diameter" and result["line_bbox"] == rule
    assert not dim.callout(w, note, rule, "ocr")
    assert not dim.callout(w, {**note, "unit": "m"}, rule, "layout")


def test_oval_strip_is_an_additional_view_and_cannot_assign_status(monkeypatch):
    image = Image.new("L", (1200, 800), 255)
    ImageDraw.Draw(image).ellipse((240, 620, 360, 700), outline=0, width=3)
    ImageDraw.Draw(image).text((268, 669), "AMENDED", fill=0)
    assert not stamps.lower_arc(Image.new("L", (32, 80)))
    region = [200, 775, 300, 875]
    strip = rec.preview(image, region, oval=True)
    with Image.open(io.BytesIO(base64.b64decode(strip))) as preview:
        assert preview.width > preview.height and preview.getextrema()[0] < 160
    monkeypatch.setattr(stamps, "stamp_shape", lambda _: (240, 55, 360, 135))
    hint = stamps.oval_hint(image.crop((0, 564, 1200, 800)))
    assert hint["shape"] == "oval" and hint["confidence"] is None
    assert hint["review_required"] and "value" not in hint

    def proposed(source, api, hints, notes):
        hints.append(hint.copy())
        return [], []

    reader = rec.Reader()
    monkeypatch.setattr(reader, "engine", lambda: None)
    monkeypatch.setattr(rec, "scan", proposed)
    monkeypatch.setattr(rec, "_prepare_scan", lambda im: (im, 0, False))
    for show, slots in ((False, 3), (True, 1), (True, 2)):
        reader.previews = slots
        doc = reader.examine(image, allow_ocr=True, show=show)
        [item] = doc["stamp_hints"]
        assert not doc["hits"] and ("preview_png" in item) == show
        assert ("arc_preview_png" in item) == (show and slots >= 2)
        assert reader.previews == (0 if show else slots)


def test_sign_grid_needs_two_sections_and_a_unit_on_each_row():
    ws = [cell("Posts", 65, 540, 28, 10), cell("Foundations", 65, 620, 48, 10)]
    for y, key, fig in [
        (570, "Diameter", "76.1"),
        (590, "Length", "3350"),
        (620, "Length", "1400"),
        (640, "Width", "450"),
        (660, "Depth", "700"),
    ]:
        ws.extend([cell(key, 160, y, 42, 8), cell(fig, 233, y, 21, 8), cell("mm", 382, y, 12, 8)])
    ws += [
        cell("Mounting", 65, 475, 39, 8),
        cell("height", 108, 475, 26, 8),
        cell("2100", 214, 475, 20, 8),
        cell("mm", 382, 475, 12, 8),
    ]
    found = list(dim.sign_grid(ws))
    assert [v["value_mm"] for v in found] == ["76.1", "3350", "1400", "450", "700", "2100"]
    for item in found:
        assert item["unit_basis"] == "row_unit" and item["unit_note"]["bbox"][0] == 382
        assert item["review_required"] and item["label_bbox"][0] < item["bbox"][0]
    assert found[1]["label"] == "Post length" and found[2]["label"] == "Foundation length"
    for missing in (0, 1, 3, 4, 5, 8, 12, 16):
        assert not list(dim.sign_grid(ws[:missing] + ws[missing + 1 :]))
    assert not list(dim.sign_grid(ws + [cell("min", 143, 660, 15, 8)]))
    assert not list(dim.sign_grid(ws + [cell("300", 267, 640, 13, 8)]))
    assert not list(dim.sign_grid(ws[:4] + [replace(ws[4], text="m")] + ws[5:]))
