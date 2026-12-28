"""The separate title check must leave the ordinary drawing limits intact."""

import io
import time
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


def plot(n=100, width=4, height=1, channels=3, annotation=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=1000, height=710)
    if annotation:
        page[NameObject("/Annots")] = ArrayObject()
    stream = DecodedStreamObject()
    space = "RGB" if channels == 3 else "G"
    start = f"BI\n/W {width}\n/H {height}\n/BPC 8\n/CS /{space}\nID\n".encode()
    pixels = b"\x70" * (width * height * channels)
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
    monkeypatch.setattr(plots.ocr, "tess_words", lambda *_: next(items))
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
    assert {"check_cad_strips", "plot_titles_only", "no_full_scan", "stamp_not_checked"} == set(
        result["issues"]
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"n": 90},
        {"n": 513},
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
