"""Short frame recognition requires geometry, text and repeat agreement."""

import time

import pytest
from PIL import Image, ImageDraw

from uk_data_mcp import _archive_worker as worker
from uk_data_mcp import _short_stamp as stamp
from uk_data_mcp.assurance import recognition as ocr
from uk_data_mcp.assurance.title_block import Word


def draw(image, x=2024, y=1194, *, border=True, label=True, cross=False):
    d = ImageDraw.Draw(image)
    if border:
        d.rectangle((x, y, x + 259, y + 79), outline=0, width=7)
    if label:
        # Synthetic strokes with a two / five split. Supply OCR readings separately.
        for a, b in [(16, 41), (46, 70), (96, 123), (130, 149), (163, 173), (184, 214), (219, 245)]:
            d.rectangle((x + a, y + 20, x + b, y + 60), fill=0)
    if cross:
        d.line((x, y, x + 259, y + 79), fill=0, width=8)


def reading(first="AS", second="BUILT", confidence=90):
    return [Word(first, 35, 125, 280, 865, confidence), Word(second, 357, 142, 955, 840, 96)]


def test_two_complete_readings_keep_the_original_location(monkeypatch):
    modes = []

    def read(api, patch, area, mode):
        assert patch.mode == "L" and patch.width > 200 and area == ocr.PAGE
        modes.append(mode)
        return reading()

    monkeypatch.setattr(ocr, "tess_words", read)
    with Image.new("L", (3200, 2100), 255) as image:
        draw(image)
        assert stamp.find(image, None) == {
            "source_text": "AS BUILT",
            # Frame interior y = 1202 to 1266 on the full 2100-pixel sheet.
            "bbox": [635, 572, 712, 603],
        }
        assert modes == [7, 6]
        draw(image, 1330, 910)
        assert stamp.find(image, None) is None
        assert modes == [7, 6]


@pytest.mark.parametrize("options", [{"label": False}, {"border": False}, {"cross": True}])
def test_empty_or_incomplete_frames_are_withheld(monkeypatch, options):
    monkeypatch.setattr(ocr, "tess_words", lambda *_: pytest.fail("Unexpected OCR"))
    with Image.new("L", (3200, 2100), 255) as image:
        draw(image, **options)
        assert stamp.find(image, None) is None


@pytest.mark.parametrize(
    "other",
    [
        [],
        reading("NOT"),
        reading("AS", "BUILD"),
        reading("AS", "BUILT", 79),
        [Word("NOT", 1, 2, 13, 18, 99), *reading()],
        [Word("AS", 1, 2, 115, 131, 98), Word("BUILT", 116, 870, 967, 991, 98)],
    ],
)
def test_disagreement_low_confidence_and_nearby_text_are_rejected(monkeypatch, other):
    responses = iter([reading(), other])
    monkeypatch.setattr(ocr, "tess_words", lambda *_: next(responses))
    with Image.new("L", (261, 45), 255) as row:
        assert not stamp._phrasing(row, None)


def inset_box(img, x, *, closed=True):
    dr = ImageDraw.Draw(img)
    if closed:
        dr.rectangle((x, 120, x + 88, 164), outline=0)
    else:
        dr.line((x, 120, x + 88, 120), fill=0)
    for a, b in ((9, 15), (18, 24), (34, 40), (44, 50), (53, 55), (58, 66), (70, 78)):
        dr.rectangle((x + a, 125, x + b, 134), fill=0)
    for y in (141, 149, 156):
        dr.rectangle((x + 6, y, x + 68, y + 2), fill=0)


def test_reduced_certification_form_requires_a_single_closed_frame(monkeypatch):
    monkeypatch.setattr(ocr, "tess_words", lambda *_: reading())
    with Image.new("L", (900, 600), 255) as img:
        inset_box(img, 475, closed=False)
        assert stamp.embedded(img, None) is None
        inset_box(img, 475)
        assert stamp.embedded(img, None) == (475, 120, 564, 165)
        inset_box(img, 235)
        assert stamp.embedded(img, None) is None


def test_reduced_certification_form_rejects_any_extra_word(monkeypatch):
    monkeypatch.setattr(ocr, "tess_words", lambda *_: [Word("NOT", 1, 2, 13, 18, 99), *reading()])
    with Image.new("L", (900, 600), 255) as img:
        inset_box(img, 475)
        assert stamp.embedded(img, None) is None


def test_inset_result_survives_skipping_the_full_page(monkeypatch):
    phrase = {"source_text": "AS BUILT", "bbox": [452, 520, 509, 547], "method": "inset_ocr"}

    def embed(data, issues, *, reader, result):
        result["stamp"] = phrase
        issues.append("no_full_scan")

    monkeypatch.setattr(worker, "_pdf", embed)
    result = worker.run(b"%PDF-placeholder", (time.monotonic(), time.process_time()))
    assert result["issues"] == ["no_full_scan"]
    assert result["stamp"] == phrase


def test_crowded_rectangles_are_bounded_and_partial(monkeypatch):
    with Image.new("L", (4800, 240), 0) as ink:
        d = ImageDraw.Draw(ink)
        for j in range(0, 4800, 4):
            d.line((j, 36, j, 126), fill=255)
            d.line((j, 165, j, 222), fill=255)
        with pytest.raises(ocr._DenseArea):
            stamp._sides(ink)

    def dense(*args):
        raise ocr._DenseArea()

    monkeypatch.setattr(worker, "_stamp", dense)
    monkeypatch.setattr(worker.raster, "render", lambda *_: Image.new("L", (3200, 2100), 255))
    monkeypatch.setattr(ocr.Reader, "engine", lambda self: object())
    result = worker.run(b"II*\x00", (time.monotonic(), time.process_time()))
    assert result["stamp"] is None and "stamp_search_limit" in result["issues"]
