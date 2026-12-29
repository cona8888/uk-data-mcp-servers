"""Synthetic title cells, struck text and ambiguous scan characters."""

from dataclasses import replace

import pytest
from PIL import Image, ImageDraw
from test_bridge_fields import centred

from uk_data_mcp.assurance import drawing
from uk_data_mcp.assurance import printed_codes as codes
from uk_data_mcp.assurance import ruled_scans as ruled
from uk_data_mcp.assurance import title_block as title


def word(text, x, y, h=4, score=96):
    return replace(centred(text, x, y, h), confidence=score)


def test_revision_heading_is_not_a_number_and_a_single_letter():
    assert not list(drawing._lines("ISSUE / REVISIONS"))
    assert not list(drawing._lines("Issue / Revision", spatial=True))


def test_report_revision_is_not_a_stamp_on_a_drawing():
    words = [
        word(s, x, y, 14)
        for y, cells in [
            (605, [(650, "Revision"), (754, "As"), (785, "Built")]),
            (644, [(624, "Issue"), (696, "Purpose")]),
            (710, [(628, "Report"), (701, "Prepared")]),
        ]
        for x, s in cells
    ]
    assert not title.status_hits(words, [], "layout")
    words.extend([word("AS", 762, 912, 19), word("BUILT", 801, 912, 19)])
    assert [v["value"] for v in title.status_hits(words, [], "layout")] == ["as-built"]


@pytest.mark.parametrize("revision", ["", "B", "1"])
def test_sheet_index_stays_in_its_column_on_both_passes(revision):
    code = "998812_RUN9118_C"
    words = [
        word(v, x, 837) for v, x in (("Drawing", 860), ("No.", 872), ("Rev", 932), ("Sheet", 948))
    ]
    words.extend([word(code, 887, 850, 8), word("1", 948, 850, 8)])
    if revision:
        words.append(word(revision, 932, 850, 8))
    items = title.recognise(words, "layout")
    assert {h["value"] for h in items if h["key"] == "drawing_id"} == {code}
    assert [h["value"] for h in items if h["key"] == "revision"] == ([revision] if revision else [])
    items.append(title.hit("revision", words[5], "Revision", "ocr"))
    title.sheet_column(words, items, allow_number=False)
    assert all(h["bbox"][0] < 942 for h in items)


def test_cannot_add_a_number_from_sheet_context_after_a_veto():
    words = [
        word(v, x, 837) for v, x in (("Drawing", 860), ("No.", 872), ("Rev", 932), ("Sheet", 948))
    ]
    words.append(word("998812_RUN9118_C", 887, 850, 8))
    items = []
    title.sheet_column(words, items, allow_number=False)
    assert not items


def test_explicit_component_grid_separates_revision_from_the_combined_number():
    fields = "3435015 XYZ AB XX D H 191118 P07".split()
    headers = "PROJECT ORG FUNCTION SPATIAL FORM DISCIPLINE NUMBER REV".split()
    cells = [(w, x) for w, x in zip(headers, range(723, 991, 35), strict=True)]
    words = [word(q, x, 926) for q, x in cells]
    words.extend(word(v, x, 936, 6) for v, (_, x) in zip(fields, cells, strict=True))
    words.extend(
        [word("Drawing", 724, 913), word("No:", 737, 913), word("-".join(fields), 806, 913, 5)]
    )
    items = title.recognise(words, "layout")
    assert {h["value"] for h in items if h["key"] == "drawing_id"} == {"-".join(fields[:-1])}
    assert {h["value"] for h in items if h["key"] == "revision"} == {fields[-1]}
    assert not list(title._component_columns(words[1:]))


@pytest.mark.parametrize("value", ["410/RBO2", "O8OBD"])
def test_ambiguous_ocr_glyphs_do_not_invent_zeroes(value):
    assert title.ambiguous_ocr_number(value)
    assert not title.ambiguous_ocr_number(value.replace("O", "0"))


def test_lower_case_letter_needs_the_complete_number_and_the_isolated_glyph(monkeypatch):
    monkeypatch.setattr(codes, "_component", lambda *args: True)

    def lookup(other="74z", isolated="74z", confidence=88):
        views = [(1, [word(f"REF01-STA-{s}-DR-R-11111", 100, 100)]) for s in ("74z", "742z", other)]
        return codes.lower_case(
            "REF01-STA-742-DR-R-11111",
            views,
            lambda im: [word(isolated, 100, 100, score=confidence)],
        )

    assert lookup().text == "REF01-STA-74z-DR-R-11111"
    assert not lookup("742")
    assert not lookup("742z")
    assert not lookup(isolated="742")
    assert not lookup(confidence=71)


def test_bilingual_title_needs_a_clear_matching_cell():
    words = [
        word("Rhif", 720, 920, 8),
        word("Lluniad", 746, 920, 8),
        word("Drawing", 726, 931, 8),
        word("No.", 750, 931, 8),
        word("Rev", 851, 921, 5),
        word("Scales", 632, 861),
        word("Sheet", 902, 861),
        word("A", 610, 858),
        word("B", 630, 900),
        word("Drg", 726, 894),
    ]
    area = codes.bilingual_number(words)
    assert area
    code = word("259/GA/899", 804, 929, 9)
    assert codes.read_bilingual(area, lambda *a: [code])["value"] == code.text
    assert not codes.read_bilingual(
        area, lambda _, size, mode: [code if size == 3500 else replace(code, text="259/GA/898")]
    )
    assert not codes.bilingual_number([*words, code])
    assert not codes.bilingual_number(words[1:])


def test_revision_letter_must_be_printed_below_the_right_heading():
    box = word("859/BC/309", 856, 912, 12)
    item = title.hit("drawing_id", box, "Drawing number", "ocr")

    def lookup(a, b, heading="REV"):
        def check(rect, size, mode):
            if mode == 6:
                return [word("Drawing", 810, 912, 7), box, word(heading, 898, 904, 6)]
            return [word(a if size == 3500 else b, 898, 913, 9)]

        return codes.adjacent_revision(item, check)

    assert lookup("D", "D")["value"] == "D"
    assert not lookup("D", "B")
    assert not lookup("D", "D", "Sheet")
    assert not lookup("O", "O")


def test_central_zero_has_to_be_open_and_read_twice():
    area = (0, 0, 45, 30)
    image = Image.new("L", (45, 30), 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle((16, 2, 28, 27), outline=0, width=3)
    panel = ruled.Panel(image, area, lambda *args: [word("0", 21, 15)])
    assert ruled._middle_zero(panel, area)
    assert not ruled._middle_zero(ruled.Panel(image, area, lambda *args: [word("6", 21, 15)]), area)
    draw.line((16, 13, 28, 13), fill=0, width=3)
    assert not ruled._middle_zero(panel, area)


def test_condensed_code_never_replaces_a_clearly_printed_title(monkeypatch):
    monkeypatch.setattr(ruled, "_tables", lambda im: [True])
    monkeypatch.setattr(ruled, "_history", lambda *args: True)
    monkeypatch.setattr(ruled, "_legacy_title", lambda panel: ["first"])

    def check(a, b):
        values = iter([word(v, 880, 911, 9) for v in (a, b)])
        monkeypatch.setattr(ruled, "_compact_serial", lambda p: next(values))
        return ruled.footer(None, None, retry=lambda: None)[0]

    assert check("709/C/557", "709/C/557") == ["first"]
    monkeypatch.setattr(ruled, "_legacy_title", lambda panel: [])
    assert check("709/C/557", "709/C/557")[0]["value"] == "709/C/557"
    assert not check("709/C/557", "769/C/557")
    monkeypatch.setattr(ruled, "_history", lambda *args: None)
    assert not check("709/C/557", "709/C/557")
