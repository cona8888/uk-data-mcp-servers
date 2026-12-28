"""The separate title check must leave the ordinary drawing limits intact."""

import io
import time
import zlib
from contextlib import closing

import pypdfium2 as pdf
import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, NameObject

from uk_data_mcp import _archive_worker as worker
from uk_data_mcp import _report_insets as plots
from uk_data_mcp.assurance import _pdf_worker as limits
from uk_data_mcp.assurance.title_block import Word

CODE = "XYZ/A/054/BR/078"


def plot(n=100, width=4, height=1, channels=3, annotation=False, compressed=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=1000, height=710)
    if annotation:
        page[NameObject("/Annots")] = ArrayObject()
    stream = DecodedStreamObject()
    space = "RGB" if channels == 3 else "G"
    start = f"BI\n/W {width}\n/H {height}\n/BPC 8\n/CS /{space}\nID\n".encode()
    pixels = b"\x70" * (width * height * channels)
    if compressed:
        start = (
            f"BI\n/CS/{space}\n/W {width}\n/H {height}\n/BPC 8\n/F/Fl\n"
            f"/DP<</Predictor 15\n/Columns {width}\n/Colors 3>>\nID "
        ).encode()
        pixels = zlib.compress(b"\0" + pixels)
    stream.set_data(
        b"".join(
            f"q 3 0 0 1 50 {i + 10} cm\n".encode() + start + pixels + b"\nEI Q\n" for i in range(n)
        )
    )
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def cells(number=CODE, rev="0", first=False, confidence=94):
    x, y = (30, 32) if first else (841, 926)
    words = [
        Word("Drawing", x, y, x + 12, y + 4, 96),
        Word("number", x + 14, y, x + 25, y + 4, 96),
        Word(number, x + 5, y + 7, x + 82, y + 16, confidence),
    ]
    if not first:
        words += [Word("Rev", 966, y, 974, y + 4, 93), Word(rev, 968, y + 7, 972, y + 16, 95)]
    return words


def run(monkeypatch, results):
    items = iter(results)
    monkeypatch.setattr(plots.ocr.Reader, "engine", lambda _: object())
    monkeypatch.setattr(plots.ocr, "tess_words", lambda *_: next(items, []))
    monkeypatch.setattr(
        worker.raster, "render", lambda *_: pytest.fail("Do not render the full plot")
    )
    return worker.run(plot(), (time.monotonic(), time.process_time()))


def test_colour_strips_support_crops_but_not_full_sheet_rendering(monkeypatch):
    raw = plot()
    with pdf.PdfDocument(raw) as doc, closing(doc[0]) as page:
        with pytest.raises(limits.RasterLimit):
            limits._large_image(page)
        assert plots._colour_strips(raw, page)
    result = run(monkeypatch, [cells(first=True)] * 2 + [cells()] * 2)
    assert result["number"]["source_text"] == CODE
    assert result["number"]["bbox"] == [35, 39, 112, 48]
    assert result["number"]["repeat_bbox"] == [846, 933, 923, 942]
    assert result["revision_lead"]["source_text"] == "0"
    assert not {"fields", "dimensions", "decision"} & result.keys()
    assert result["stamp"] is None and result["footer"] is None
    assert {"check_cad_strips", "plot_crops_only", "no_full_scan", "stamp_not_checked"} == set(
        result["issues"]
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"n": 90},
        {"n": 769},
        {"n": 256, "width": 110},
        {"height": 2},
        {"width": 129},
        {"channels": 1},
        {"annotation": True},
    ],
)
def test_reject_nonqualifying_colour_strips(kwargs):
    raw = plot(**kwargs)
    with pdf.PdfDocument(raw) as doc, closing(doc[0]) as page:
        assert not plots._colour_strips(raw, page)


@pytest.mark.parametrize(
    "last",
    [
        cells("XYZ/A/054/BR/077"),
        cells("XYZ/A/054/BR/07O"),
        cells()[1:],
        cells(confidence=60),
        cells() + [Word("/A", 925, 933, 928, 942, 97)],
        cells() + cells(),
    ],
)
def test_missing_heading_or_conflicting_code_withholds_both_fields(monkeypatch, last):
    result = run(monkeypatch, [cells(first=True)] * 2 + [cells(), last])
    assert "number" not in result and "revision_lead" not in result
    assert "stamp_not_checked" in result["issues"]


@pytest.mark.parametrize("last", [cells(rev="O"), cells(rev="3"), cells()[:-2], cells(rev="000")])
def test_revision_cannot_be_guessed_from_a_suffix_or_disagreement(monkeypatch, last):
    result = run(monkeypatch, [cells(first=True)] * 2 + [cells(), last])
    assert result["number"]["source_text"] == CODE and "revision_lead" not in result


def test_interruption_is_not_a_blank_or_a_verified_cell(monkeypatch):
    def stop(_):
        raise plots.ocr._TimeLimit

    monkeypatch.setattr(plots.ocr.Reader, "engine", stop)
    result = worker.run(plot(), (time.monotonic(), time.process_time()))
    assert {"ocr_time_limit", "no_full_scan", "stamp_not_checked"} <= set(result["issues"])
    assert "number" not in result and "revision_lead" not in result


def test_verified_compressed_rows_with_predictor():
    raw = plot(n=514, compressed=True)
    with pdf.PdfDocument(raw) as doc, closing(doc[0]) as page:
        with pytest.raises(limits.RasterLimit):
            limits._large_image(page)
        assert plots._colour_strips(raw, page)


def test_one_bounded_row_per_verified_inline_object():
    header = (
        b"BI\n/CS/RGB\n/W 4\n/H 1\n/BPC 8\n/F/Fl\n/DP<</Predictor 15\n/Columns 4\n/Colors 3>>\nID "
    )

    def valid(data, prefix=header, filters=("FlateDecode",)):
        return plots._rgb_row(b"q " + prefix + data + b"\nEI Q", 2, 4, data, list(filters))

    good = zlib.compress(b"\4" + b"X" * 12)
    assert valid(good)
    assert not valid(good, header.replace(b"Columns 4", b"Columns 5"))
    assert not valid(good, filters=("FlateDecode", "FlateDecode"))
    assert not valid(good, header.replace(b"Predictor 15", b"Predictor 10"))
    for data in (
        good + good,
        good[:-1],
        zlib.compress(b"\5" + b"X" * 12),
        zlib.compress(b"\0" * 12),
        zlib.compress(b"\0" * 100_000),
        b"invalid",
    ):
        assert not valid(data)


def wording(text, left=842, top=850, confidence=96):
    row = []
    for token in text.split():
        width = len(token) * 3
        row.append(Word(token, left, top, left + width, top + 6, confidence))
        left += width + 2
    return row


def test_span_is_a_separate_label_with_units_and_locator(monkeypatch):
    code = "XYZ/A/054/X/078"
    pair = [cells(code, first=True)] * 2 + [cells(code)] * 2
    title = wording("GENERAL ARRANGEMENT", top=840) + wording("360m MAIN SPANS")
    result = run(monkeypatch, pair + [title] * 2)
    assert result["main_span_lead"] == {
        "method": "span_ocr",
        "page": 1,
        "context": "title",
        "source_text": "360m MAIN SPANS",
        "printed_value": "360m",
        "bbox": [842, 850, 854, 856],
        "line_bbox": [842, 850, 885, 856],
    }
    assert not {"dimensions", "fields", "decision"} & result.keys()
    note = wording("3. Tower arrangement shown for 420m main span.", top=77)
    result = run(monkeypatch, pair + [[], note, note])
    assert result["main_span_lead"]["context"] == "note"
    assert result["main_span_lead"]["printed_value"] == "420m"
    for extra in ([title, title, note, note], [title, []], [title, title[:-1]]):
        assert "main_span_lead" not in run(monkeypatch, pair + extra)


@pytest.mark.parametrize(
    "text",
    [
        "360 MAIN SPANS",
        "360mm MAIN SPAN",
        "36Om MAIN SPANS",
        "360m SIDE SPAN",
        "360m MAIN SPANS TYP",
        "360m MAIN SPAN / 420m MAIN SPAN",
        "360m MAIN SPANS?",
    ],
)
def test_withhold_unclear_or_ambiguous_main_spans(text):
    headings = wording("GENERAL ARRANGEMENT", top=840)
    assert plots._span_line(headings + wording(text), "title") is None


def test_heading_and_confidence_required_for_main_spans():
    headings = wording("GENERAL ARRANGEMENT", top=840)
    assert plots._span_line(wording("360m MAIN SPANS"), "title") is None
    assert plots._span_line(headings + wording("360m MAIN SPAN", confidence=80), "title") is None
    assert plots._span_line(wording("Do not use 360m main span."), "note") is None
