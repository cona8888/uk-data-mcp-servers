"""An archive label stays a lead even when the heading is very clear."""

import io
from contextlib import nullcontext

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from test_title_block import sheet

from uk_data_mcp import _archive_wording as wording
from uk_data_mcp import _archive_worker as worker
from uk_data_mcp.assurance.title_block import Word


def printed(phrase="AS BUILT", mode="0 Tr", extra=()):
    doc = PdfWriter()
    page = doc.add_page(PdfReader(io.BytesIO(sheet("DR-001", extra=extra))).pages[0])
    stream = page.get_contents().get_data()
    part = DecodedStreamObject()
    part.set_data(
        stream.replace(
            b"1620 290 Td <4153204255494c54>",
            f"1620 290 Td {mode} <{phrase.encode('ascii').hex()}>".encode(),
        )
    )
    assert part.get_data() != stream
    page[NameObject("/Contents")] = doc._add_object(part)
    out = io.BytesIO()
    doc.write(out)
    return out.getvalue()


def test_pdf_wording_is_a_location_only(monkeypatch):
    monkeypatch.setattr(worker.raster, "render", lambda *_: pytest.fail("unexpected render"))
    value = worker.run(printed(), None)
    assert value["wording"] == {
        "page": 1,
        "source_text": "AS BUILT",
        "bbox": [810, 783, 850, 793],
        "method": "pdf_wording",
    }
    assert value["issues"] == ["no_full_scan", "stamp_not_checked"]
    assert value["stamp"] is None
    assert "as_built" not in value


@pytest.mark.parametrize(
    "changes",
    [
        {"mode": "3 Tr"},
        {"mode": "1 Tr"},
        {"mode": "1 1 1 rg"},
        {"phrase": "NOT AS BUILT"},
        {"phrase": "ISSUE AS BUILT DRAWINGS AFTER COMPLETION"},
        {"phrase": "BAS BUILT"},
        {"extra": [(1120, 630, 30, "AS BUILT")]},
        {"extra": [(1550, 290, 18, "NOT")]},
    ],
)
def test_does_not_promote_hidden_ambiguous_or_negative_wording(changes):
    result = {}
    worker._pdf(printed(**changes), [], result=result)
    assert "wording" not in result


@pytest.mark.parametrize("mode", ["0 Tr", "3 Tr"])
def test_no_render_over_budget_even_if_text_is_present(monkeypatch, mode):
    def over(*_):
        raise worker.limits.RasterLimit("Raster budget")

    monkeypatch.setattr(worker.limits, "_large_image", over)
    monkeypatch.setattr(worker.raster, "render", lambda *_: pytest.fail("unexpected render"))
    monkeypatch.setattr(wording, "notice", lambda *_: pytest.fail("unexpected notice"))
    value = worker.run(printed(mode=mode), None)
    assert ("wording" in value) == (mode == "0 Tr")
    assert {"check_render_limit", "archive_image_skipped", "stamp_not_checked"} <= set(
        value["issues"]
    )
    assert value["stamp"] is None


@pytest.mark.parametrize("fault", ["", "negated", "disagree", "unclear", "no-survey-note"])
def test_notice_requires_repeated_reading_and_survey_note(monkeypatch, fault):
    a = Word("AS", 120, 110, 140, 130, 95)
    b = Word("BUILT", 145, 110, 185, 130, 95)
    repeat = {
        "negated": [Word("NOT", 104, 110, 117, 130, 99), a, b],
        "disagree": [a, Word("BUILT", 155, 110, 195, 130, 99)],
        "unclear": [a, Word("BUILT", 145, 110, 185, 130, 60)],
    }.get(fault, [a, b])
    message = "THE CONTRACTOR DID NOT CARRY OUT A SITE SURVEY TO VERIFY THIS DRAWING"
    if fault == "no-survey-note":
        message = message.replace("SITE SURVEY", "DESK STUDY")
    body = [Word(s, 105, 150, 150, 165, 90) for s in message.split()]
    words = iter([[a, b], repeat, body])
    monkeypatch.setattr(wording.ocr, "region", lambda *_: nullcontext(None))
    monkeypatch.setattr(wording.ocr, "tess_words", lambda *_: next(words))
    hit = wording._notice(None, (100, 100, 200, 200), None)
    if fault:
        assert hit is None
    else:
        assert hit == {
            "page": 1,
            "method": "notice_ocr",
            "source_text": "AS BUILT",
            "bbox": [120, 110, 185, 130],
            "note_bbox": [100, 100, 200, 200],
        }
