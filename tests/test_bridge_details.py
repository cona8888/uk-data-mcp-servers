"""Synthetic bridge details, hand-drawn headers and failure boundaries."""

from __future__ import annotations

import base64
import io
from contextlib import closing
from dataclasses import replace

import pypdfium2 as pdf
import pytest
from PIL import Image, ImageDraw
from pypdf import PdfWriter
from pypdf.generic import (
    BooleanObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)
from test_bridge_scans import fail, metric, row

from uk_data_mcp.assurance import _pdf_worker as worker
from uk_data_mcp.assurance import bridge_sections as sections
from uk_data_mcp.assurance import component_grid as components
from uk_data_mcp.assurance import dimension_lines as lines
from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import printed_codes, span_chain
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance import ruled_scans as scans
from uk_data_mcp.assurance import scan_schedules as schedules
from uk_data_mcp.assurance.drawing import _lines
from uk_data_mcp.assurance.title_block import Word, hit


def paths(*operators):
    writer = PdfWriter()
    page = writer.add_blank_page(width=1000, height=1000)
    obj = DecodedStreamObject()
    obj.set_data("\n".join(operators).encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(obj)
    buf = io.BytesIO()
    writer.write(buf)
    return pdf.PdfDocument(buf.getvalue())


def arrows(*, gap=True, incomplete=False):
    shafts = ["109 900 m 185 900 l S", "215 900 m 291 900 l S"]
    heads = ["100 900 m 109 899 l 109 901 l h f", "300 900 m 291 901 l 291 899 l h f"]
    if not gap:
        shafts = ["109 900 m 291 900 l S"]
    return paths(*shafts, *heads[: 1 if incomplete else 2])


def evaluate(document, words, note, existing=()):
    with document as doc, closing(doc[0]) as pg:
        return list(lines.interrupted(pg, words, note, existing, dim._candidate, rec.transform))


def symbols():
    return [*row("BRIDGE ELEVATION PARAPET", x=400), Word("4280", 190, 96, 210, 104)]


def test_opposed_arrows_require_actual_text_in_gap_and_unit_evidence():
    words = symbols()
    [result] = evaluate(arrows(), words, metric())
    assert result["kind"] == "unassigned"
    assert result["value_mm"] == "4280" and result["review_required"]
    assert result["bbox"] == [190, 96, 210, 104]
    assert result["line_bbox"] == [100, 99, 300, 101]
    assert result["unit_note"] == metric()
    assert not evaluate(arrows(), words, None)
    assert not evaluate(arrows(), words, {**metric(), "unit": "m"})
    assert not evaluate(arrows(), words, metric("ocr"))
    assert not evaluate(arrows(), words[:-1], metric())
    assert not evaluate(arrows(), words + [words[-1]], metric())
    assert not evaluate(arrows(), words + row("TBC", x=211, y=96), metric())
    assert not evaluate(arrows(), words, metric(), [result])
    assert not evaluate(arrows(gap=False), words, metric())
    assert not evaluate(arrows(incomplete=True), words, metric())
    assert not evaluate(arrows(), [words[-1]], metric())


def ticks(broken=False):
    operations = ["0.5 w", "98 894 m 302 894 l S"]
    for x in (100, 300):
        for dx, dy in ((1, 1), (-1, -1), (0, 2), (0, -2)):
            operations.append(f"{x} 894 m {x + dx} {894 + dy} l S")
    if broken:
        operations.pop()
    return paths(*operations)


def test_diagonal_ticks_need_vertical_witnesses_and_a_centred_value():
    words = symbols()
    [item] = evaluate(ticks(), words, metric())
    assert item["line_bbox"] == [100, 105, 300, 107]
    assert item["kind"] == "unassigned" and item["value_mm"] == "4280"
    assert not evaluate(ticks(True), words, metric())
    words[-1] = replace(words[-1], left=200, right=220)
    assert not evaluate(ticks(), words, metric())


def test_unsupported_path_does_not_remove_verified_labels(monkeypatch):
    def unsupported(*args):
        raise pdf.PdfiumError("bad path")

    canvas = Image.new("L", (1000, 1000), 255)
    ImageDraw.Draw(canvas).line((100, 202, 180, 202), fill=0)
    monkeypatch.setattr(lines, "interrupted", unsupported)
    monkeypatch.setattr(rec, "region", lambda *args: canvas)
    monkeypatch.setattr(dim, "unit_notes", lambda *args: [metric()])
    flags = []
    items = rec._dimensions(object(), row("Width 870mm"), None, flags)
    assert [v["value_mm"] for v in items] == ["870"]
    assert "check_dimension_unreadable" in flags


@pytest.mark.parametrize(
    "text, kind, amount",
    [
        ("32mm DIA. STEEL ANCHORS", "diameter", "32"),
        ("20mm DIAMETER ANCHOR", "diameter", "20"),
        ("300mm THICK FACING STONE\nMASONRY PIER JACKET WALL", "thickness", "300"),
        ("EXISTING 1.65m WIDE\nSTONE MASONRY FOUNDATION", "width", "1650"),
    ],
)
def test_labelled_details_and_qualifiers(text, kind, amount):
    rows = [row(item, y=100 + i * 10) for i, item in enumerate(text.splitlines())]

    def read(groups):
        return list(sections.sections(groups, None, dim._candidate))

    [detail] = read(rows)
    assert detail["kind"] == kind and detail["value_mm"] == amount
    assert detail["review_required"] and detail["label_bbox"]
    assert not read([*rows, row("approx.", x=72, y=100)])
    assert not read([*rows, row("TBC", x=88, y=100)])
    assert not read([row("32mm DIA. STEEL ANCHORS MINIMUM")])
    if len(rows) > 1:
        assert not read([rows[0]])
        assert not read([rows[0], row("TEMPORARY SUPPORT", y=110)])
        assert not read([*rows, row("ASSUMED", x=rows[1][-1].right + 2, y=110)])


def test_aligned_names_use_complete_captions_and_veto_ambiguous_values():
    head = [Word("3.8m", 111, 200, 129, 208)]
    limit = [Word("HEADROOM", 100, 210, 140, 218)]
    rows = [head, limit, row("BRIDGE", y=450)]
    [item] = list(sections.sections(rows, None, dim._candidate))
    assert (item["kind"], item["value_mm"]) == ("clearance", "3800")
    for more in [row("min.", x=131), row("varies", x=130), limit]:
        assert not list(sections.sections([*rows, more], None, dim._candidate))


def test_complete_ink_check_can_only_resolve_a_confusable_character():
    assert components.compatible(["DI8"], {"D18"})
    assert components.compatible(["BO5"], {"B05"})
    for conflicting in ("C05", "B09", "B15", "B5", "B055"):
        assert not components.compatible(["BO5"], {conflicting})
    assert not components.compatible(["BO5", "BO6"], {"B05"})


def test_overprint_repair_requires_a_complete_aligned_set_of_headings():
    printed = row("DRAWING NUMBER REVISION 1100", x=710, y=893)
    doubled = [replace(w, text="".join(ch * 2 for ch in w.text)) for w in printed]
    assert components.undouble(doubled) == printed[:3] + doubled[3:]
    assert components.undouble(doubled[:2]) == doubled[:2]
    doubled[2] = replace(doubled[2], top=810, bottom=818)
    assert components.undouble(doubled) == doubled


def test_wrapped_continuation_requires_two_matching_full_codes():
    item = hit("drawing_id", Word("BX24/6", 830, 900, 862, 910, 91), "Drawing number", "ocr")
    labels = [Word("PAGE", 864, 886, 880, 894, 92), Word("ROAD", 835, 911, 857, 920, 95)]

    def check(value):
        return row(value, x=740, y=836)

    result = printed_codes.wrapped_code(item, labels, lambda *args: check("BX24/6/ROAD"))
    assert result["value"] == "BX24/6/ROAD" and result["bbox"][-1] == 920
    values = iter([check("BX24/6/ROAD"), check("BX24/6/LOAD")])
    assert not printed_codes.wrapped_code(item, labels, lambda *args: next(values))
    assert not printed_codes.wrapped_code(item, labels + [labels[1]], fail)
    assert printed_codes.wrapped_code(item, labels[:1], fail) == item


def test_project_column_and_referenced_sheet_are_not_complete_identifiers():
    lead = hit("drawing_id", Word("AB12345", 770, 911, 804, 919, 94), "Drawing number", "ocr")
    letters = Word("XYZ", 818, 911, 830, 919, 98)
    assert printed_codes.fragment(lead, row("PROJECT ORIGINATOR", 770, 896) + [letters])
    assert not printed_codes.fragment(lead, row("PROJECT", 770, 896) + [letters])
    other = {**lead, "bbox": [580, 890, 620, 898]}
    assert printed_codes.fragment(other, row("DRAWING", 856, 890))
    for s in ("DWG NO. AB12345\nREFER TO", "SEE\nDRAWING NO: AB12345"):
        assert list(_lines(s))[0][1:] == ("problem", "check_drawing_references", None)
    assert list(_lines("Drawing No. AB12345"))[0][1] == "drawing_id"


def test_literal_original_issue_stays_distinct_from_a_blank_issue():
    number = hit("drawing_id", Word("D-267", 820, 911, 854, 919), "Drawing number", "layout")
    labels = row("Rev Orig.", x=860, y=911)
    headings = row("Date", x=860, y=925)
    rev = components.original_issue(labels + headings, [number])
    assert rev["value"] == "Orig." and rev["method"] == "layout"
    assert not components.original_issue(labels, [number])
    assert not components.original_issue(labels[:1] + headings, [number])
    assert not components.original_issue(labels + headings, [number, rev])


def test_archive_slashes_and_conflicting_reads():
    img = Image.new("L", (143, 31), 255)
    draw = ImageDraw.Draw(img)
    for a in (10, 23, 34, 66, 102, 113, 125):
        draw.rectangle((a, 5, a + 7, 24), fill=0)
    for x in (48, 86):
        draw.line((x + 5, 5, x, 24), width=3, fill=0)

    class Synthetic:
        image = img
        middle = "H"
        code = "275/H/394"

        def line(self, rect, variant, *, mode=7):
            x, y, r, b = rect
            if r - x > 110:
                value = self.code
            elif mode == 10:
                value = self.middle
            else:
                value = "275" if x < 45 else "394"
            return [Word(value, x, y, r, b, 94)]

    pane = Synthetic()
    body = (9, 5, 135, 25)
    assert scans._separated_serial(pane, body).text == "275/H/394"
    pane.middle = "8"
    assert not scans._separated_serial(pane, body)
    pane.middle = "H"
    pane.code = "275/H/399"
    assert not scans._separated_serial(pane, body)
    draw.rectangle((45, 0, 56, 30), fill=255)
    assert not scans._separated_serial(pane, body)


def test_proposal_heading_supports_manual_orientation_without_register_fields(monkeypatch):
    words = row("FOR APPROVAL", 710, 804) + row("BRIDGE", 894, 831)
    words += row("PROPOSED DECK REPLACEMENT", 866, 850)
    assert rec._proposal_heading(words)
    assert not rec._proposal_heading(words[:-1])
    assert not rec._proposal_heading(words[:-1] + [replace(words[-1], confidence=48)])
    assert not rec._proposal_heading(words + words[:2])
    assert not rec._proposal_heading(row("NOT", 699, 804) + words)
    assert not rec._proposal_heading(words[:2] + words[3:])
    image = Image.new("L", (240, 340), 0)
    readings = iter([[], words])
    monkeypatch.setattr(rec, "tess_words", lambda *a: next(readings))
    hits, flags = rec._sideways(image, None)
    assert hits == []
    assert set(flags) == {"check_turn_clockwise", "check_proposed_drawing"}
    assert rec._reading_turn(hits, flags) == 270
    assert rec._reading_turn([], ["check_orientation"]) == 0
    assert rec._reading_turn([], ["check_turn_anticlockwise"]) == 90


def packed_fax(*, mode=-1, columns=300, rotation=0, extra=b"", mirror=False, overlay=False):
    """A generated G4 bitmap with a blank margin. The tests lower the pixel limit."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=400)
    img = Image.new("1", (300, 200), 1)
    ImageDraw.Draw(img).rectangle((20, 30, 250, 60), fill=0)
    with io.BytesIO() as compressed:
        img.save(compressed, "TIFF", compression="group4")
        with Image.open(compressed) as tiff:
            (offset,) = tiff.tag_v2[273]
            (length,) = tiff.tag_v2[279]
            content = compressed.getvalue()[offset : offset + length]
    scan = DecodedStreamObject()
    scan.set_data(content)
    scan.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(300),
            NameObject("/Height"): NumberObject(200),
            NameObject("/BitsPerComponent"): NumberObject(1),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
            NameObject("/Filter"): NameObject("/CCITTFaxDecode"),
            NameObject("/DecodeParms"): DictionaryObject(
                {
                    NameObject("/K"): NumberObject(mode),
                    NameObject("/Columns"): NumberObject(columns),
                    NameObject("/Rows"): NumberObject(200),
                    NameObject("/BlackIs1"): BooleanObject(True),
                }
            ),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): writer._add_object(scan)})}
    )
    if overlay:
        page["/Resources"][NameObject("/Font")] = DictionaryObject()
    content = DecodedStreamObject()
    transform = b"-600 0 0 400 600 0" if mirror else b"600 0 0 400 0 0"
    content.set_data(b"q " + transform + b" cm /Im0 Do Q\n" + extra)
    page[NameObject("/Contents")] = writer._add_object(content)
    if rotation:
        page.rotate(rotation)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_single_g4_scan_has_one_bounded_preview_and_cannot_supply_form_text(monkeypatch):
    data = packed_fax()
    assert not worker._strict(data)["fax"]
    monkeypatch.setattr(rec, "MAX_PIXELS", 100)
    monkeypatch.setattr(worker, "MAX_FAX_PREVIEW", 90000)
    assert worker._strict(data)["fax"] == {0: (300, 200)}

    class Inspector:
        def out_of_time(self):
            return False

        def examine(self, im, *, allow_ocr, show):
            assert im.mode == "L" and im.width * im.height <= 90000
            assert im.getextrema() == (0, 255)
            assert allow_ocr and not show
            return {"issues": []}

    doc = worker.read_one(base64.b64encode(data), Inspector(), False)
    assert doc["pages"] == [""]
    assert doc["regions"] == [{"issues": ["check_reduced_scan"]}]
    result = worker.read_one(base64.b64encode(data), Inspector(), True, {"page": 1})
    assert result["preview_png"] and "check_reduced_scan" in result["issues"]
    assert "readings" not in result
    monkeypatch.setattr(worker, "MAX_FAX_BYTES", 7999)
    assert not worker._strict(data)["fax"]


@pytest.mark.parametrize(
    "changed",
    [
        {"rotation": 90},
        {"mode": 0},
        {"overlay": True},
        {"columns": 299},
        {"extra": b"10 10 m 100 100 l S"},
        {"extra": b"q /Im0 Do Q"},
    ],
)
def test_fax_exception_is_narrow(monkeypatch, changed):
    monkeypatch.setattr(rec, "MAX_PIXELS", 100)
    assert not worker._strict(packed_fax(**changed))["fax"]


def test_mirrored_fax_returns_original_restriction(monkeypatch):
    monkeypatch.setattr(rec, "MAX_PIXELS", 100)
    data = packed_fax(mirror=True)
    assert worker._strict(data)["fax"] == {0: (300, 200)}
    result = worker.read_one(base64.b64encode(data), rec.Reader(), False)
    assert result["regions"] == [{"issues": ["pdf_raster_limit"]}]


@pytest.mark.parametrize(
    "readings, expected",
    [
        (["18.2m"] * 3 + [""], "18200"),
        (["18.2m"] * 3 + ["10.2m"], None),
        (["18.2m"] * 3 + ["182m"], None),
        (["18,2m"] * 4, None),
        (["18.2m"] * 2 + [""] * 2, None),
        (["18.2"] * 4, None),
    ],
)
def test_elevation_reads_require_repeated_decimal_and_explicit_unit(
    monkeypatch, readings, expected
):
    panel = scans.Panel(Image.new("L", (800, 600)), rec.PAGE, fail)
    votes = iter(readings)
    monkeypatch.setattr(span_chain, "_centred", lambda *a: (240, 100, 275, 123))
    monkeypatch.setattr(span_chain, "_read", lambda *a: row(next(votes), 300, 170))
    item = span_chain._value(panel, None, 131, 100, 412, False, dim._candidate)
    if expected is None:
        assert item is None
    else:
        assert (item["kind"], item["value_mm"], item["printed_unit"]) == ("span", expected, "m")
        assert item["line_bbox"][0] < item["bbox"][0] < item["line_bbox"][2]
        assert item["review_required"] and item["unit_basis"] == "value"


def test_span_chain_needs_named_abutments_and_consecutive_pier_labels(monkeypatch):
    img = Image.new("L", (5210, 2800), 255)
    words = row("BRIDGE ELEVATION PIER ABUTMENT PLAN", 400, 390)
    supports = [900, 1300, 1700, 2100]
    monkeypatch.setattr(
        span_chain, "_rules", lambda *a: [(550, 400, 4200, supports), (630, 401, 4200, [])]
    )
    monkeypatch.setattr(span_chain, "_pier", lambda _, x, y: 4 - supports.index(x))
    monkeypatch.setattr(span_chain, "_abutment", lambda *a: False)
    monkeypatch.setattr(span_chain, "_value", lambda *a: {"call": a[2:6]})

    def read():
        return list(span_chain.read(img, words, fail, fail))

    assert not read()
    monkeypatch.setattr(span_chain, "_abutment", lambda *a: True)
    actual = read()
    assert [v["call"] for v in actual] == [
        (550, 900, 1300, False),
        (550, 1300, 1700, False),
        (550, 1700, 2100, False),
        (630, 401, 4200, True),
    ]
    assert all(v["label_bbox"] for v in actual)
    monkeypatch.setattr(
        span_chain, "_pier", lambda _, x, y: 5 if x == 1300 else 4 - supports.index(x)
    )
    assert not read()
    words.pop()
    assert not read()


def test_paired_arrows_must_have_full_thin_shaft():
    im = Image.new("L", (1200, 500))
    draw = ImageDraw.Draw(im)
    draw.line((110, 300, 1080, 300), 255)
    for x in [110, 320, 520, 730, 935, 1080]:
        draw.line((x, 220, x, 372), 255)
        for side in (1, -1):
            if x == 110 and side < 0 or x == 1080 and side > 0:
                continue
            draw.rectangle(
                (
                    x + side * 5 if side > 0 else x - 11,
                    298,
                    x + side * 11 if side > 0 else x - 5,
                    302,
                ),
                255,
            )
    assert list(span_chain._rules(im, 400)) == [(300, 110, 1080, [320, 520, 730, 935])]
    draw.rectangle((114, 295, 129, 305), 0)
    assert not list(span_chain._rules(im, 400))


def test_issue_in_own_column_needs_complete_number_and_label():
    words = [
        Word("Drawing", 882, 955, 897, 961, 95),
        Word("No.", 898, 955, 906, 961, 95),
        Word("Issue", 961, 955, 973, 961, 95),
        Word("ZZ/8456", 917, 967, 938, 975, 95),
        Word("C", 965, 969, 969, 975, 95),
    ]
    assert scans.last_issue(words, "ZZ/8456")["value"] == "C"
    assert not scans.last_issue(words, "ZZ/8457")
    assert not scans.last_issue(words[1:], "ZZ/8456")
    assert not scans.last_issue(words[:-1] + [replace(words[-1], text="O")], "ZZ/8456")
    assert not scans.last_issue(words + row("D", 970, 970), "ZZ/8456")


def test_printed_separators_exclude_the_revision_cell():
    parts = [
        ("Drawing", 848, 889, 859, 893),
        ("No.", 860, 889, 865, 892),
        ("Revision", 944, 889, 955, 892),
        ("ZZZ", 855, 898, 875, 908),
        ("-", 878, 904, 881, 905),
        ("XY3", 884, 898, 903, 908),
        ("-", 907, 904, 909, 905),
        ("892", 913, 898, 927, 908),
        ("Scale:", 860, 918, 869, 922),
    ]
    words = [Word(*p, 95) for p in parts]
    assert scans.split_hyphens(words).text == "ZZZ-XY3-892"
    assert not scans.split_hyphens(words[:-1])
    assert not scans.split_hyphens(words[:4] + words[5:])
    assert not scans.split_hyphens(words + [Word("A", 929, 898, 935, 908, 95)])


def test_conditional_mortar_note_repeats_including_reference():
    first = row("32mm thick mortar (if kerbs", 145, 121, 5)
    second = row("are dry laid - see note 6)", 150, 129, 5)
    rect = (135, 105, 245, 150)
    good = first + second
    item = schedules._kerb(good, rect)
    assert (item["value_mm"], item["label"]) == ("32", "Mortar if kerbs are dry laid")
    assert "note 6" in item["context"] and item["label_bbox"][3] >= 134
    for bad in [
        first,
        good[:-1],
        good + [Word("max", 136, 121, 142, 126, 95)],
        first + second + second,
        first + row("are dry laid unless approved)", 150, 129, 5),
        first + [replace(w, confidence=49) for w in second],
        first + row("are dry laid - see note 6)", 173, 129, 5),
    ]:
        assert not schedules._kerb(bad, rect)
    overview = [Word("MORTAR", 178, 122, 190, 126, 40), *row("KERBS", 202, 122)]

    def result(repeat):
        votes = iter([good, repeat])
        return list(
            schedules.confirmed(overview, lambda *_: None, lambda *_: next(votes), lambda im: im)
        )

    assert len(result(good)) == 1
    assert result(good[:-1] + [replace(good[-1], text="7)")]) == []
    assert result([replace(good[0], text="82mm"), *good[1:]]) == []


def test_diameter_cell_must_have_crossed_ring_explicit_unit_and_one_value():
    image = Image.new("L", (800, 250), 255)
    draw = ImageDraw.Draw(image)
    for y in (15, 87, 146, 220):
        draw.line((0, y, 799, y), 0, 2)
    # A 21 x 35 crossed ring and five separated dummy characters.
    ring = Image.new("L", (21, 35), 255)
    draw = ImageDraw.Draw(ring)
    draw.ellipse((0, 4, 20, 30), fill=0)
    draw.ellipse((3, 9, 17, 25), fill=255)
    draw.line((4, 34, 16, 0), 0, 4)
    image.paste(ring, (300, 99))
    draw = ImageDraw.Draw(image)
    for x in [334, 368, 402, 436, 470]:
        draw.rectangle((x, 104, x + 26, 133), 0)
    rect = (20, 574, 180, 639)
    heading = row("STANDARD PIPE SIZE", 74, 582, 9)
    reading = Word("225mm", 81, 600, 119, 609, 92)

    def inspect(img, words, suffix="225mm"):
        return schedules._standard_pipe(
            img, rect, lambda _, box, mode: row(suffix) if mode == 7 else words
        )

    assert inspect(image, heading + [reading])["value_mm"] == "225"
    assert inspect(image, heading + [reading, reading]) is None
    assert inspect(image, heading + [reading], "255mm") is None
    assert inspect(image, heading + [reading], "225") is None
    assert inspect(image, heading + [replace(reading, text="9225mm")]) is None
    assert inspect(image, [replace(heading[0], text="Non-standard"), *heading[1:], reading]) is None
    draw.rectangle((296, 95, 323, 137), 255)
    draw.ellipse((300, 102, 320, 130), outline=0, width=3)
    assert inspect(image, heading + [reading]) is None
