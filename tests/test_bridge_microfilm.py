"""Synthetic tests for archive marks, small annotations and qualified notes."""

import math
from dataclasses import replace
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from test_bridge_scans import fail, metric, row

from uk_data_mcp.assurance import bridge_labels, bridge_sections, film_notes, microfilm
from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import qualified_bridge as qualified
from uk_data_mcp.assurance import recognition as rec
from uk_data_mcp.assurance.title_block import Word


def test_microfilm_header_must_not_confuse_units_scale_and_roll():
    assert microfilm._header(row("Microfilming date roll number scale in centimetres"))
    assert microfilm._header(row("Microfilm date reel scale inches"))
    for word in ("Microfilm", "date", "reel", "scale", "inches"):
        assert not microfilm._header(row("Microfilm date reel scale inches".replace(word, "")))
    assert not microfilm._header(row("As built scale 1 in 50 date revision"))


def test_no_stamp_from_incomplete_frame_or_options(monkeypatch):
    patch = Image.new("L", (622, 120), 255)
    assert microfilm._single_line(patch) is None
    a = Word("AS", 49, 215, 179, 685, 90)
    b = Word("CONSTRUCTED", 230, 225, 950, 705, 92)
    assert microfilm._stamp_phrase([a, b]).text == "AS CONSTRUCTED"
    assert microfilm._stamp_phrase([a, replace(b, text="BUILT.")])
    for bad in (
        [b],
        [a],
        [*row("NOT"), a, b],
        [a, b, *row("OPTION")],
        [replace(a, text="IS"), b],
        [a, replace(b, text="PROPOSED")],
        [replace(a, left=180), b],
        [a, replace(b, right=780)],
        [a, replace(b, top=800, bottom=970)],
        [a, replace(b, confidence=44)],
    ):
        assert microfilm._stamp_phrase(bad) is None
    assert microfilm._stamp_phrase([replace(a, text="as"), b], restored=True) is None
    assert microfilm._stamp_phrase([a, replace(b, confidence=72)], restored=True) is None
    monkeypatch.setattr(microfilm, "_windows", lambda *_: [(patch, 0, 8, 4, (50, 10, 672, 130))])
    monkeypatch.setattr(microfilm, "_single_line", lambda p: p)
    monkeypatch.setattr(rec, "_time_left", lambda _: 10)
    api = SimpleNamespace(started=None)

    def run(readings):
        seq = iter(readings)
        monkeypatch.setattr(rec, "tess_words", lambda *args: next(seq))
        return microfilm.stamp(Image.new("L", (1000, 800)), api)

    assert run([[a, b], [], [], []]) is None
    assert run([[a, b], [a, b], [a, replace(b, text="BUILT")], []]) is None
    mark = run([[], [], [], [], [a, b], [a, b], [], []])
    assert mark["separate_mark"] and mark["source_text"] == "AS CONSTRUCTED"
    assert mark["key"] == "document_type" and mark["value"] == "as-built"
    assert mark["bbox"] == [58, 17, 680, 168]


def test_segment_agreement_and_raised_suffix(monkeypatch):
    im = Image.new("L", (78, 28), 255)

    def probe(samples, rule):
        seq = iter(row(x) for x in samples)
        monkeypatch.setattr(rec, "tess_words", lambda *args: next(seq))
        return microfilm._reading(None, im, [(1, 1, 7)] * len(samples), rule)

    assert probe(["21", "21", "27"], r"[0-9]{2}") is None
    assert probe(["32", "3"], r"[0-9]{2}") is None
    assert probe(["XY", "XY"], r"[A-Z]{2}") == ("XY", 96)
    assert probe(["Z", "2"], r"[A-Z]") is None
    assert not microfilm._segments(im)
    ink = Image.new("L", (90, 50), 0)
    ImageDraw.Draw(ink).line((14, 44, 24, 5), fill=255, width=3)
    assert microfilm._slash(ink, (12, 27))
    ImageDraw.Draw(ink).line((37, 44, 37, 5), fill=255, width=3)
    assert not microfilm._slash(ink, (35, 40))


def test_diagonal_and_detached_leading_ink_are_checked():
    im = Image.new("L", (160, 90), 255)
    box = (46, 24, 109, 54)
    assert film_notes._prefix(im, box) == box
    draw = ImageDraw.Draw(im)
    draw.rectangle((38, 26, 43, 50), fill=0)
    assert film_notes._prefix(im, box) == (38, 24, 109, 54)
    draw.rectangle((29, 24, 43, 53), fill=0)
    assert film_notes._prefix(im, box) is None
    dec = Image.new("L", (160, 90), 255)
    ImageDraw.Draw(dec).rectangle((40, 50, 42, 53), fill=0)
    assert film_notes._prefix(dec, box) is None
    assert film_notes._prefix(im, (2, 4, 64, 25)) is None


def test_repeated_dimensions_are_explicit_and_require_agreement():
    def check(*samples):
        return film_notes._agreed([row(s) for s in samples])

    assert check("245 mm", "245mm.") == ("245", 96)
    assert not check("245 mm")
    assert not check("245 mm", "245mm", "745mm")
    for bad in (
        "24.5mm",
        "-245mm",
        "245m",
        "2 45 cm",
        "245",
        "245mm+",
        "1:245mm",
        "245mm2",
        "24 to 45 mm",
        "0mm",
        "01mm",
    ):
        assert not check(bad, bad)
    assert not film_notes._agreed([row("135mm", conf=50), row("135mm", conf=71)])


def test_film_glyphs_and_conflicting_notes(monkeypatch):
    parts = [(19, 20, 31, 39), (33, 20, 45, 39), (47, 26, 63, 39), (65, 26, 81, 39)]
    matches = list(film_notes.pairs(parts))
    assert len(matches) == 1 and film_notes.score(matches[0]) > 4
    assert not list(film_notes.pairs(parts[:3]))
    im = Image.new("L", (260, 60), 255)

    def probe(values, narrow=False):
        seq = iter(values)
        monkeypatch.setattr(film_notes, "_read", lambda *args: row(next(seq)))
        return film_notes._caption(None, im, (20, 12, 100, 40), "95", [(1, 0)] * 3, narrow=narrow)

    assert probe(["95mm Dia. pipe"] * 3)[0] == "diameter"
    assert probe(["95mm wearing course"] * 3)[0] == "thickness"
    assert probe(["95mm Dia. pipe", "95mm Dia. pipe", "75mm dia."], True) is False
    assert probe(["95mm - 110mm"] * 3) is False
    assert probe(["95mm"] * 3 + ["height ="] * 3)[0] == "height"
    assert not probe(["95mm"] * 3 + ["height", "height", "height"])
    assert probe(["95mm"] * 3, True) is None


def test_finished_mark_survives_detail_timeout_without_an_issue(monkeypatch):
    import pypdfium2 as pdf

    from uk_data_mcp.bridge_check import raster

    api = SimpleNamespace(stopped=False)
    page = SimpleNamespace(
        get_size=lambda: (1550, 1050),
        get_objects=lambda **kw: iter([SimpleNamespace(get_px_size=lambda: (7400, 5100))]),
    )
    monkeypatch.setattr(pdf.raw, "FPDFPage_CountObjects", lambda _: 1)
    monkeypatch.setattr(rec, "region", lambda *args: Image.new("L", (100, 100)))
    monkeypatch.setattr(rec, "tess_words", lambda *args: row("DATE SCALE INCHES ROLL"))
    monkeypatch.setattr(raster, "render_checked_page", fail)
    assert not microfilm.inspect(page, api, [], [], [])
    monkeypatch.setattr(rec, "tess_words", lambda *args: row("MICROFILM DATE SCALE INCHES ROLL"))
    monkeypatch.setattr(raster, "render_checked_page", lambda p: Image.new("L", (100, 100)))
    monkeypatch.setattr(microfilm, "stamp", lambda *a: {"key": "document_type"})
    monkeypatch.setattr(microfilm, "number", lambda *a: None)

    def stop(*args):
        yield {"value_mm": "123"}
        raise rec._TimeLimit

    monkeypatch.setattr(film_notes, "read", stop)
    hits, figs, warnings = [], [], []
    assert microfilm.inspect(page, api, hits, figs, warnings)
    assert hits == [{"key": "document_type"}]
    assert figs == [{"value_mm": "123"}]
    assert "check_missing_issue" in warnings and "check_archive_number" in warnings
    assert "ocr_detail_limit" in warnings and api.stopped


def test_film_notes_cost_limits(monkeypatch):
    api = SimpleNamespace(started=None)
    monkeypatch.setattr(rec, "_time_left", lambda _: 2)
    monkeypatch.setattr(film_notes, "_glyphs", fail)
    with pytest.raises(rec._TimeLimit):
        list(film_notes.read(None, api))
    monkeypatch.setattr(rec, "_time_left", lambda _: 18)
    monkeypatch.setattr(film_notes, "_glyphs", lambda _: [None] * 14001)
    with pytest.raises(ValueError, match="components"):
        list(film_notes.read(None, api))


def test_separate_sheet_suffix_not_a_revision():
    def identify(tail, rev="REV", extra=()):
        base = "AB123456/APP/1.2.3"
        hits = [
            {
                "key": "drawing_id",
                "label": "Drawing number",
                "value": base,
                "bbox": [350, 802, 425, 810],
            },
            {"key": "revision", "value": "1", "bbox": [460, 802, 468, 810]},
        ]
        qualified.title_letter(
            [Word(tail, 427, 802, 438, 810), Word(rev, 456, 792, 472, 800), *extra], hits
        )
        assert hits[1]["value"] == "1"
        return hits[0]["value"].removeprefix(base)

    assert identify("(B)") == "(B)"
    assert not identify("(1)")
    assert not identify("(B)", "SCALE")
    assert not identify("(B)", extra=row("C", 441, 802))


def test_minimum_headroom_requires_unique_aligned_neighbours(monkeypatch):
    def read(names):
        words = {
            "6400": Word("6400", 100, 97, 104, 105, None),
            "MIN": Word("MIN", 105, 102, 109, 108, None),
            "HEADROOM": Word("HEADROOM", 105, 94, 109, 101, None),
            "MAX": Word("MAX", 101, 100, 105, 106, None),
            "6500": Word("6500", 96, 94, 100, 102, None),
        }

        def select(text, raw, start, finish, *args):
            return [words[raw[start:finish]]], -math.pi / 2

        monkeypatch.setattr(bridge_sections, "_oriented_run", select)
        return list(qualified.minima(None, names, None, 0, None, 1))

    assert read("6400 MIN HEADROOM")[0][1].text == "6400"
    assert not read("6400 MAX HEADROOM")
    assert not read("6400 MIN MAX HEADROOM")
    assert not read("6400 MIN HEADROOM 6500")
    assert not read("6400 MIN")
    assert not read("6400.5 MIN HEADROOM")


def test_qualifications_and_unit_basis_are_retained():
    def probe(rows, note=None):
        return list(bridge_labels.read(rows, sum(rows, []), note, dim._candidate))

    lines = [row("ASSUMED MINIMUM CLEARANCE FROM FGL TO DECK"), row("SOFFIT = 3.8m", y=210)]
    items = probe(lines)
    assert [(v["kind"], v["value_mm"]) for v in items] == [("clearance", "3800")]
    assert "Assumption" in items[0]["context"]
    assert not probe([lines[0], lines[1], lines[1]])
    assert not probe([lines[0], row("SOFFIT = 3.8", y=210)])
    assert not probe([lines[0], row("SOFFIT = 3.8m", x=150, y=210)])
    rows = [row("BRIDGE", y=130), row("12345 APPROX. SKEW SPAN")]
    assert not probe(rows)
    assert not probe(rows, metric("ocr"))
    item = probe(rows, metric())[0]
    assert item["label"].lower() == "approx. skew span" and "Approximate" in item["context"]
    assert item["unit_basis"] == "sheet_note"
    assert not probe([*rows, row("OR", 168, 200)], metric())


def test_unassigned_requires_arrows_and_both_extension_lines(monkeypatch):
    # Number offset to one side, with its two arrows below the explicit mm.
    im = Image.new("L", (580, 210), 255)
    box = (251, 78, 330, 98)
    draw = ImageDraw.Draw(im)
    draw.line((112, 103, 432, 103), fill=0, width=2)
    assert not film_notes._bounded_rule(im, box)
    for a, b in ((112, 135), (432, 409)):
        draw.polygon([(a, 103), (b, 99), (b, 107)], fill=0)
    assert not film_notes._bounded_rule(im, box)
    draw.line((112, 30, 112, 185), fill=0, width=2)
    assert not film_notes._bounded_rule(im, box)
    draw.line((432, 30, 432, 185), fill=0, width=2)
    left, top, right, bottom = film_notes._bounded_rule(im, box)
    assert left <= 112 and right >= 432 and top <= 103 <= bottom
    entry = (
        box,
        (290, 84, 310, 98),
        (310, 84, 330, 98),
        [(251, 78, 265, 98), (266, 78, 278, 98), (278, 78, 290, 98)],
    )
    monkeypatch.setattr(film_notes, "_caption", lambda *a, **kw: None)
    monkeypatch.setattr(film_notes, "_read", lambda *args: row("315 mm"))
    result = film_notes._extract(im, None, entry)
    assert result["kind"] == "unassigned" and result["line_bbox"]
    from scripts.check_scan_review import check_trace

    assert check_trace({"page": 1, **result})["value_mm"] == "315"
    draw.rectangle((174, 90, 221, 115), fill=255)
    assert film_notes._extract(im, None, entry) is None
