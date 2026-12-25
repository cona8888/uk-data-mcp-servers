"""Independent checks for local OCR of framed marks and dimensions on crowded sheets."""

import io

import pypdfium2 as pdf
import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from test_dimensions import line
from test_section_dimensions import read
from test_title_block import sheet

from uk_data_mcp.assurance import boxed_stamps, printed_codes, stamp_cells
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance.drawing import _extract
from uk_data_mcp.assurance.title_block import status_hits, status_warnings, words_from_glyphs


def _mark():
    img = Image.new("L", (520, 230), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle((220, 100, 439, 185), outline=220, width=4)
    for x in range(251, 410, 22):
        for y in (116, 150):
            draw.rectangle((x, y, x + 7, y + 18), fill=220)
    return img


def _read_mark(img, a, b, *, tilted=False):
    texts = iter((a, b))
    return boxed_stamps.read_frame(
        img,
        lambda part: line(next(texts), score=95),
        lambda box, size, angle: rec.restore_box(box, rec.PAGE, size, angle),
        tilted=tilted,
    )


def test_pale_mark_needs_both_sides_and_two_reads():
    a = "AS BUILT DRAWING"
    image = _mark()
    hit = _read_mark(image, a, a)
    assert hit["method"] == "ocr" and hit["separate_mark"]
    assert hit["source_text"] == "AS BUILT" and hit["value"] == "as-built"
    x, y, r, b = hit["bbox"]
    assert x < 630 < r and y < 620 < b
    assert not _read_mark(image, a, "AS CONSTRUCTED DRAWING")
    ImageDraw.Draw(image).rectangle((436, 110, 444, 171), fill=255)
    assert not _read_mark(image, a, a)


@pytest.mark.parametrize(
    "text",
    [
        "AS BUILT",
        "□ AS BUILT DRAWING",
        "AS BUILT DETAILS REQUIRED",
        "AS BUILT?",
        "NOT AS BUILT DRAWING",
        "AS CONSTRUCTED EXAMPLE",
        "ISSUED FOR APPROVAL",
        "AS SUBJECT TO SURVEY",
        "AS BUILT DRAWING CANCELLED",
        "AS RUILT DRAWING",
    ],
)
def test_incomplete_choice_or_qualified_stamp_never_counts(text):
    assert not _read_mark(_mark(), text, text)


def test_angled_frame_is_mapped_back_to_the_original():
    # The sloping label must still be highlighted on the unturned sheet.
    source = _mark().rotate(24, resample=Image.Resampling.BILINEAR, fillcolor=255)
    a = "AS BUILT DRAWING"
    mark = _read_mark(source, a, a, tilted=True)
    x, y, r, b = mark["bbox"]
    assert x < 647 < r and y < 486 < b


def test_centred_status_choices_are_not_current_status():
    text = (
        line("FOR APPROVAL", x=800, y=720)
        + line("CONSTRUCTION", x=801, y=730)
        + line("AS BUILT", x=809, y=740)
    )
    assert "check_status_options" in status_warnings(text)
    assert not status_hits(text, [], "layout")


def test_inset_title_needs_a_closed_box_and_clean_context():
    image = Image.new("L", (500, 290), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((54, 42, 450, 142), outline=0, width=2)
    draw.line((54, 201, 450, 201), fill=0, width=2)
    area = (700, 700, 900, 840)
    text = line("AS BUILT", x=784, y=726, height=7, score=95)
    text += line("DRAWING", x=786, y=738, height=7, score=96)

    def find(words):
        return stamp_cells.inset_title(image, area, words, rec._rulings(image, 0.6))

    assert find(text).token == "ASBUILTDRAWING"
    assert not find(text + line("NOT", x=751, y=726, score=85))
    assert not find(text + line("REQUIRED", x=770, y=750, score=95))
    draw.line((54, 62, 54, 130), fill=255, width=6)
    assert not find(text)


def test_owner_sheet_row_ignores_other_title_fields_but_rejects_ambiguous_serial():
    words = (
        line("Drawing No", x=758, y=920, height=5, score=91)
        + line("Sheet", x=915, y=920, height=5, score=93)
        + line("Rev", x=950, y=920, height=5, score=96)
        + line("C1_ENG_0051", x=840, y=926, height=11, score=95)
        + line("Q", x=954, y=929, height=7, score=90)
        + line("X9_ENG_0041", x=841, y=890, height=11, score=95)
    )
    result = printed_codes.sheet_row(words)
    assert [v["value"] for v in result] == ["C1_ENG_0051", "Q"]
    assert not printed_codes.sheet_row(words + line("C1_ENG_0057", x=831, y=926, score=93))
    assert not printed_codes.sheet_row([w for w in words if w.text != "Sheet"])
    assert not printed_codes.sheet_row([w for w in words if w.text != "Rev"])


def test_sheet_row_disagreement_abstains_without_correcting_a_character(monkeypatch):
    first = dict(key="drawing_id", value="X1_DD_1024", confidence=91, bbox=[410, 840, 512, 875])
    second = {**first, "value": "X1_DD_1025"}
    answers = iter(([first], [second], [], []))
    monkeypatch.setattr(rec, "region", lambda *a: None)
    monkeypatch.setattr(rec, "tess_words", lambda *a: [])
    monkeypatch.setattr(printed_codes, "sheet_row", lambda w: next(answers))
    assert not rec._sheet_row(None, None)


def test_multiline_identifier_not_recovered_from_flattened_first_line():
    block = line("Drawing No.", x=623, y=920, height=6)
    block += line("MultipleLines_", x=623, y=934, height=8)
    block += line("FinalText_V7", x=623, y=945, height=8)
    block += line("Drawing No.", x=824, y=847, height=6)
    block += line("09", x=833, y=857, height=8)
    assert not any(h["key"] == "drawing_id" for h in rec.recognise(block, "layout"))
    doc = _extract(
        {
            "pages": ["Drawing No: FinalText_V7\nRevision: V7"],
            "regions": [{"issues": ["check_drawing_references"]}],
        },
        "sheet.pdf",
        "0" * 64,
        "test",
    )
    assert "drawing_id" not in doc["fields"] and "revision" not in doc["fields"]


def _crowded_page(rotation):
    writer = PdfWriter()
    page = writer.add_page(PdfReader(io.BytesIO(sheet("Bx-444"))).pages[0])
    stream = DecodedStreamObject()
    stream.set_data(
        b"BT /F1 12 Tf 155 740 Td (CLEARANCE: 0.99m) Tj ET\n"
        b"BT /F1 10 Tf 0.85 -0.52 0.52 0.85 235 742 Tm (10) Tj ET"
    )
    page[NameObject("/Contents")] = writer._add_object(stream)
    if rotation:
        page.rotate(rotation)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_sloping_tens_cannot_change_990_to_100990_mm():
    with pdf.PdfDocument(_crowded_page(0)) as doc:
        kept = []
        all_chars, aspect = rec._glyphs(doc[0], horizontal=kept)
        assert len(all_chars) == len(kept) + 2
        [value] = read(words_from_glyphs(kept, aspect))
        assert value["kind"] == "clearance" and value["value_mm"] == "990"
        result = rec.Reader().examine(doc[0], allow_ocr=False, show=False)
        assert [v["value_mm"] for v in result["dimensions"]] == ["990"]
    with pdf.PdfDocument(_crowded_page(90)) as doc:
        kept = []
        rec._glyphs(doc[0], horizontal=kept)
        assert not kept
