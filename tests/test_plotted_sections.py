"""Synthetic drawing labels and linework. No connection or vendor PDFs required."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from test_bridge_fields import centred
from test_dimensions import line

from uk_data_mcp.assurance import (
    component_grid,
    printed_codes,
    recognition,
    stamps,
    title_block,
)
from uk_data_mcp.assurance import plot_lettering as plot
from uk_data_mcp.assurance import plotted_sections as sections
from uk_data_mcp.assurance.title_block import join


def ink(text, x=100, y=100, h=4, score=95):
    return replace(centred(text, x, y, h), confidence=score)


def row(text, x=80, y=100):
    return line(text, x=x, y=y, height=5, score=94)


def test_ink_crop_requires_two_reads_without_an_intervening_conflict(monkeypatch):
    def read(*tokens):
        monkeypatch.setattr(plot.ink, "_reads", lambda *_: iter([[ink(v)] for v in tokens]))
        return plot._agreed(True, None, plot._HEIGHT)

    assert read("22m", "22m").text == "22m"
    assert not read("22m")
    assert not read("22m", "23m", "22m")
    assert not read("22m", "22", "22mm")


def test_revision_requires_inked_numeric_example_and_same_strokes(monkeypatch):
    def render(pattern):
        image = Image.new("L", (32 * len(pattern), 44), 255)
        draw = ImageDraw.Draw(image)
        for i, part in enumerate(pattern):
            x = 32 * i + 3
            if part == "-":
                draw.line((x, 20, x + 18, 20), fill=0, width=3)
            elif part == "0":
                draw.ellipse((x, 2, x + 23, 41), outline=0, width=4)
            else:
                draw.rectangle((x, 2, x + 23, 41), fill=0)
        return image, (20, 30, 90, 40)

    monkeypatch.setattr(
        plot, "_agreed", lambda crop, api, pattern, **kw: ink("2" if pattern == r"\d" else "P")
    )
    monkeypatch.setattr(plot.ink, "_reads", lambda *_: iter([[ink("PO2")], [ink("P02")]]))
    ref = ink("ABC-123-0501")
    code = render("-0501")
    assert plot._zero(render("P02"), code, ref, None).text == "P02"
    assert not plot._zero(render("P02"), render("-5501"), ref, None)
    assert not plot._zero(render("P02"), code, replace(ref, text="ABC-123-5151"), None)
    assert not plot._zero(render("P12"), code, ref, None)
    assert not plot._zero(render("P02"), code, replace(ref, confidence=50), None)
    monkeypatch.setattr(plot.ink, "_reads", lambda *_: iter([[ink("P02")], [ink("P82")]]))
    assert not plot._zero(render("P02"), code, ref, None)


def test_profile_excludes_legend_and_ambiguous_coordinate_pairs():
    spots = dict(
        metres=[ink("", 222, 100), ink("", 222, 700)],
        type=[ink("", 222, 680)],
        X=[ink("", 222, 107), ink("", 222, 707)],
        Y=[ink("", 222, 114), ink("", 222, 714)],
    )
    (valid,) = list(plot._profiles(spots))
    assert valid[0].cy == 100
    spots["X"].append(ink("", 221, 107))
    assert not list(plot._profiles(spots))
    spots["X"].clear()
    assert not list(plot._profiles(spots))


def test_hidden_text_alone_cannot_produce_title_or_figure(monkeypatch):
    import pypdfium2.raw as raw

    page = SimpleNamespace(
        get_textpage=lambda: SimpleNamespace(count_chars=lambda: 49, close=lambda: None)
    )
    monkeypatch.setattr(raw, "FPDFPage_CountObjects", lambda p: 2300)
    monkeypatch.setattr(plot, "_hints", lambda text, api, locate: {1: "serial", 2: "number"})
    monkeypatch.setattr(plot, "_scan", lambda *args: None)
    assert plot.inspect(page, [], lambda: pytest.fail("no unambiguous visible group")) == ([], [])


@pytest.mark.parametrize(
    "forbidden", ["NOT", "DRAFT", "CANCELLED", "REQUIRED", "PROPOSED", "BASED ON"]
)
def test_levels_title_cannot_override_a_warning(forbidden):
    words = line("DRAWING TITLE", x=796, y=720, score=92)
    main = line("MEMBRANE AS BUILT", x=812, y=755, score=89)
    words += main + [ink("LEVELS", join(main).cx, 772, 9)] + line("DRAWN", x=796, y=790, score=95)
    result = stamps.level_title(words)
    assert result["value"] == "as-built"
    assert "levels" in result["label"]
    assert result["source_text"] == "AS BUILT"
    assert not stamps.level_title(words + line(forbidden, x=812, y=735, score=92))
    assert not stamps.level_title(words[:-1])


def test_suspicious_number_component_needs_review():
    value = "ABC-WER-CM-062-ZZZ-XXX-E-0123"
    assert printed_codes.conflicting_run(value, [ink(value.replace("062", "06z"), score=39)])
    assert printed_codes.conflicting_run(value, [ink(value.replace("062", "063"))])
    assert not printed_codes.conflicting_run(value, [ink(value)])
    assert not printed_codes.conflicting_run(value, [ink(value.replace("062", "06z"), score=24)])


def test_sheet_reference_needs_the_project_cell_and_full_code():
    head = (
        line("PROJECT NUMBER", x=765, y=800)
        + line("734285", x=765, y=813)
        + line("SHEET NUMBER", x=765, y=840)
    )
    code = line("734285/DWG/BR/004", x=765, y=855)
    assert title_block._sheet_identifier(head + code) == code[0]
    assert title_block._sheet_identifier(head + line("734286/DWG/BR/004", x=765, y=855)) is None
    assert title_block._sheet_identifier(head + code + code) is None


def test_seven_component_title_needs_an_independent_type_and_role_read():
    def at(text, x, y):
        return line(text, x=x, y=y - 2.5, height=5, score=95)

    words = (
        at("DRAWING NUMBER", 690, 850)
        + at("PROJECT", 820, 850)
        + at("PIN ORIGINATOR VOLUME", 690, 856)
        + at("HE1234 XYZ ABC", 690, 865)
        + at("LOC DR ZZ 0145", 690, 880)
        + at("LOCATION TYPE ROLE NUMBER", 690, 889)
    )
    base = at("LOC DR ZZ 0145", 690, 880)

    def read(first, second):
        return component_grid.printed_number(
            words, lambda box, edge, mode: first if mode == 11 else second
        )

    assert read(words, base)["value"] == "HE1234-XYZ-ABC-LOC-DR-ZZ-0145"
    assert not read(words, at("LOC DR ZZ 0146", 690, 880))
    assert not read(words, at("LOC DR XY 0145", 690, 880))
    assert not read([w for w in words if w.token != "PIN"], base)
    assert not read([replace(w, text="0155") if w.text == "0145" else w for w in words], base)


@pytest.mark.parametrize("suffix", ["", " otherwise.", " otherwise"])
def test_units_need_a_complete_note_and_no_competitor(suffix):
    r = row("All dimensions are in millimetres unless stated" + suffix)
    if suffix:
        assert sections._note([r], 1)["unit"] == "mm"
    else:
        assert not sections._note([r], 1)
    assert not sections._note([r, row("Dimensions in feet", y=120)], 2)
    assert not sections._note([r], 2)
    assert not sections._note([[replace(v, confidence=54) for v in r]], 1)


def test_double_read_checks_value_and_location(monkeypatch):
    monkeypatch.setattr(recognition, "region", lambda *a: Image.new("L", (90, 25), 255))

    def test(*values):
        reads = iter(values)
        monkeypatch.setattr(sections.ink, "_reads", lambda *args: iter([[next(reads)]]))
        return sections._crop(None, None, ink("2010"))

    assert test(ink("2010"), ink("2010"))[0].text == "2010"
    assert not test(ink("2010"), ink("2070"))
    assert not test(ink("2010"), ink("2010", x=104))
    assert not test(ink("2010"), ink("2010", score=45))


def test_approximate_span_keeps_the_printed_qualification():
    (q,) = sections._captions([row("Approx. 19.5m Clear Span")], None)
    assert q["raw"] == "Approx. 19.5m Clear Span"
    assert q["value_mm"] == "19500" and q["review_required"]
    assert q["unit_basis"] == "value"
    assert not list(sections._captions([row("Approx. 15000 Span")], None))


def test_closed_chain_excludes_the_other_provisional_section():
    rows = [
        row("CROSS SECTION DIMENSIONS TBC", 550, 270),
        row("DETAILED DESIGN STAGE", 550, 277),
        [ink("SECTION B", 510, 288, 6)],
        [ink("SECTION A", 150, 739, 6)],
    ]
    items = [([ink("1000", x, 700)], (x - 20, 703, x + 20, 705)) for x in (110, 150, 190)]
    items.append(([ink("3000", 150, 715)], (90, 717, 210, 719)))

    def calc(data):
        return list(
            sections._separate_sections(
                rows, data, {"unit": "mm", "method": "ocr", "confidence": 91}
            )
        )

    values = calc(items)
    assert len(values) == 4 and all("SECTION A" in v["context"] for v in values)
    assert not calc(items[1:])
    assert not calc(items[:-1] + [([ink("3050", 150, 715)], items[-1][1])])
    assert not calc([([ink("1000", 110, 700)], (92, 703, 132, 705)), *items[1:]])
    rows.pop(1)
    assert not calc(items)


def test_plotted_evidence_respects_conflicts_orientation_and_explicit_units():
    note = {
        "unit": "mm",
        "raw": "Dimensions in mm",
        "bbox": [40, 50, 60, 65],
        "confidence": 95,
        "method": "ocr",
    }
    (length,) = sections._figure(ink("3500"), ink("section"), "length", "Length", note)
    (height,) = sections._figure(ink("12m", y=350), ink("tower"), "height", "Height", None)
    issues = []
    assert recognition._dimensions(
        None, [], None, issues, plotted=[length, height], scan_units=[{**note, "unit": "m"}]
    ) == [height]
    assert "check_dimension_units" in issues
    assert not recognition._dimensions(None, [], None, [], turn=90, plotted=[length])
    other = {**length, "bbox": [a + 1 for a in length["bbox"]], "value_mm": "3600"}
    assert not recognition._dimensions(None, [], None, issues := [], plotted=[length, other])
    assert "check_dimension_conflict" in issues
