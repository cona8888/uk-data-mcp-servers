"""Printed labels and bridge geometry, independent of the public drawing sets."""

from dataclasses import replace

import pytest
from test_dimensions import line

from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance import (
    frame_dimensions,
    outlined_notes,
    recognition,
    section_openings,
    section_widths,
    span_rows,
)
from uk_data_mcp.assurance import section_callouts as callouts
from uk_data_mcp.assurance.title_block import Word

MM = {"unit": "mm", "confidence": None, "method": "layout"}


def centred(text, cx, cy, height=6):
    width = len(text) * height / 2
    return Word(text, cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2)


def figures(words, note=MM, *, vertical=None, existing=()):
    return list(
        callouts.read(
            words + line("BRIDGE", x=834, y=887), vertical, note, existing, recognition._turned_box
        )
    )


@pytest.mark.parametrize(
    "caption,kind,mm",
    [
        ("APPROX. 35.5m CLEAR SPAN", "span", "35500"),
        ("130mm SURFACING", "thickness", "130"),
        ("450mm THICK WING WALL", "thickness", "450"),
        ("5.25m MIN HEADROOM", "clearance", "5250"),
        ("1900mm CLEARANCE ENVELOPE", "clearance", "1900"),
    ],
)
def test_explicit_unit_and_caption_without_general_note(caption, kind, mm):
    (item,) = figures(line(caption), note=None)
    assert (item["kind"], item["value_mm"]) == (kind, mm)
    assert item["unit_basis"] == "value" and item["review_required"]
    assert item["bbox"] and item["label_bbox"]
    assert not figures(line(caption), note=None, existing=[item])
    assert not figures(line("NOT " + caption), note=None)


@pytest.mark.parametrize("bad", ["TO", "MAX", "±", "CM", "OR", "VARIES", "NOT", "TBC"])
def test_nearby_modifier_cannot_be_dropped(bad):
    printed = line("41500 (SKEW CLEAR SPAN)")
    (item,) = figures(printed)
    assert item["value_mm"] == "41500" and "skew" in item["label"].lower()
    assert not figures(printed, None)
    assert not figures(printed, {**MM, "unit": "m"})
    assert not figures(printed, {**MM, "method": "ocr"})
    assert not figures(printed + [centred(bad, 85, 209)])


def test_vertical_text_retains_qualifier_and_both_boxes():
    for turn in (90, 270):
        row = line("5300 MINIMUM HEADROOM")
        (item,) = figures([], vertical={turn: row})
        assert item["rotate_ccw"] == turn and item["raw"] == "5300 MINIMUM HEADROOM"
        assert item["bbox"] == recognition._turned_box([80, 215, 96, 224], turn)
        assert item["label_bbox"] == recognition._turned_box([99, 215, row[-1].right, 224], turn)
        assert "minimum" in item["label"].lower()
        assert not figures([], note=None, vertical={turn: row})


def test_same_ink_and_different_explanations_do_not_create_two_clearances(monkeypatch):
    (original,) = figures([], vertical={270: line("5200 MINIMUM HEADROOM")})
    separate = dict(original, bbox=[400, 500, 407, 524])
    other = dict(original, raw="5200", context="Reviewed vertical run")
    monkeypatch.setattr(dim, "labelled", lambda *_: [original, other, separate])
    issues = []
    assert recognition._dimensions(None, [], None, issues) == [original, separate]
    assert not issues
    other["value_mm"] = "5260"
    assert recognition._dimensions(None, [], None, issues) == [separate]
    assert issues == ["check_dimension_conflict"]


def test_split_heading_must_be_complete_and_in_a_single_row():
    cells = [Word(w, 491 + 4 * i, 750, 495 + 4 * i, 760) for i, w in enumerate("SECTION")]
    check = section_openings._section
    assert check(cells[::-1], 502, 710, 37).text == "SECTION"
    assert check(cells[:-1], 502, 710, 37) is None
    assert check(cells + [Word("S", 519, 750, 523, 760)], 502, 710, 37) is None
    cells[2] = replace(cells[2], top=752, bottom=762)
    assert check(cells, 502, 710, 37) is None


def test_ocr_needs_the_ink_at_both_sizes_including_unit_and_qualifier():
    label = line("5200 HEADROOM", score=96) + line("ENVELOPE", y=228, score=94)
    note = line("ALL DIMENSIONS IN MILLIMETRES", score=95)
    units = outlined_notes._unit(note, note)
    assert units and units["method"] == "ocr"
    (result,) = outlined_notes._pair(label, label, units)
    assert result["label"] == "Headroom envelope"
    assert result["method"] == "ocr" and result["value_mm"] == "5200"
    assert not list(outlined_notes._pair(label, label, None))
    different = note[:-1] + [replace(note[-1], text="METRES")]
    assert not outlined_notes._unit(note, different)
    for mismatch in (
        label[:-1],
        [replace(label[0], text="5250"), *label[1:]],
        [replace(label[0], confidence=40), *label[1:]],
        [replace(w, left=w.left + 4, right=w.right + 4) for w in label],
        [*label, centred("NOT", 72, 219)],
    ):
        assert not list(outlined_notes._pair(label, mismatch, units))


def test_caption_locations_alone_never_supply_dimensions(monkeypatch):
    monkeypatch.setattr(recognition, "region", lambda *_: None)
    monkeypatch.setattr(recognition, "tess_words", lambda *_: [])
    spots = [(True, 15, 31), (False, 760, 822)]
    assert not list(outlined_notes.read(None, None, spots, None, []))
    monkeypatch.setattr(
        recognition, "tess_words", lambda *_: line("ALL DIMENSIONS IN METRES", score=95)
    )
    issues = []
    assert not list(outlined_notes.read(None, None, spots, MM, issues))
    assert issues == ["check_dimension_units"]


def test_unresolved_allowances_only_return_a_review_of_the_printed_base_term():
    base = line("ELEVATION ABUTMENTS CARRIAGEWAY PARAPET SUPPORT")
    expression = line("5300 + 'S' + 150", x=200, y=200)
    x = (expression[0].left + expression[-1].right) / 2
    group = expression + [centred("MINIMUM", x, 216, 9)]
    (item,) = figures(base, vertical={270: group})
    assert item["value_mm"] == "5300" and "Base term only" in item["label"]
    assert item["raw"] == "5300 + 'S' + 150 MINIMUM"
    assert item["review_required"] and "No total" in item["context"]
    assert not figures(base, vertical={270: expression})
    assert not figures(base[:-1], vertical={270: group})
    assert not figures(base, None, vertical={270: group})


def test_exact_overprinting_only_repairs_a_unit_note_with_duplicate_glyphs():
    letters = []
    words = []
    x = 40
    for token in "ALL DIMENSIONS IN MM".split():
        start = x
        for char in token:
            letters.extend([Word(char, x, 90, x + 2, 96)] * 2)
            x += 2
        words.append(Word("".join(c * 2 for c in token), start, 90, x, 96))
        x += 2
    words.append(centred("11220000", 350, 420))
    clean = callouts.overprinted_units(words, letters)
    assert [v.text for v in clean] == ["ALL", "DIMENSIONS", "IN", "MM", "11220000"]
    assert callouts.overprinted_units(words, letters[:-1]) == words
    assert callouts.overprinted_units(words, letters + [replace(letters[0], text="X")]) == words


def test_width_chain_needs_printed_total_separate_from_components():
    labels = ["VERGE", "CARRIAGEWAY", "VERGE"]
    coords = [100, 150, 200]
    components = [centred(s, x, 250) for x, s in zip(coords, ["1500", "7300", "1500"])]
    captions = [centred(s, x, 259) for x, s in zip(coords, labels)]

    def values(*extra):
        ws = [*components, *captions, *extra]
        return sorted(z["value_mm"] for z in section_widths.read(list(dim._segments(ws)), ws, MM))

    expected = ["1500", "1500", "7300"]
    assert values() == expected
    assert values(centred("10300", 150, 235)) == ["10300", *expected]
    assert values(centred("11300", 150, 235)) == expected
    assert values(centred("10300", 150, 235), centred("10300", 170, 235)) == expected
    assert not figures(components, note=MM)
    assert not figures(components + captions, note=None)


def test_directions_and_decimal_metres_must_have_opposing_labels():
    a = line("NB CARRIAGEWAY", x=125, y=125)
    b = line("SB CARRIAGEWAY", x=235, y=125)
    x = (a[0].left + a[-1].right) / 2
    left = a + [centred("7.3m", x, 142, 9)]
    right = b + [centred("10.95m", x + 110, 142, 9)]
    assert not figures(left, note=None)
    assert not figures(left + right, note=None)
    left.append(centred("RESERVE", x + 55, 148))
    got = figures(left + right, note=None)
    assert {v["value_mm"] for v in got} == {"7300", "10950"}
    assert not figures(left + [replace(b[0], text="WB"), *right[1:]], note=None)


def test_span_count_constrains_approximate_elevation_and_stays_visible():
    def read(count, centres):
        rows = [
            line(count + " SPAN BRIDGE ON BANK SEAT ABUTMENTS"),
            [centred("ELEVATION", 500, 550)],
        ]
        for x in centres:
            rows += [[centred("12000", x, 450)], [centred("(APPROX.)", x, 458)]]
        return list(span_rows.read(rows, sum(rows, []), MM, callouts._clear))

    two = read("TWO", [400, 600])
    assert len(two) == 2 and all(z["raw"] == "12000 (APPROX.)" for z in two)
    assert not read("ONE", [400, 500, 600])
    assert not read("TWO", [500])
    assert not read("TWO", [200, 350])


def test_aligned_centrelines_exclude_overhangs_and_ambiguous_supports():
    axes = []
    for x, support in [(100, "ABUTMENT"), (220, "PIER"), (300, "ABUTMENT")]:
        axes.append([centred("CL", x, 100), centred(support, x + 20, 100)])
    other = [[centred(s, x, 108)] for x, s in [(86, "1200"), (160, "37000"), (260, "25000")]]
    rows = [*axes, *other, [centred("ELEVATION", 200, 210)]]
    got = list(span_rows.read(rows, sum(rows, []), MM, callouts._clear))
    assert [z["value_mm"] for z in got] == ["37000", "25000"]
    rows[1][1] = replace(rows[1][1], text="ABUTMENT")
    assert not list(span_rows.read(rows, sum(rows, []), MM, callouts._clear))


def test_vertical_minimum_requires_arrows_envelope_and_elevation():
    words = line("CLEARANCE ENVELOPE", x=385, y=715) + line("ELEVATION", x=360, y=748)
    row = [centred("5250", 320, 397, 4), centred("(MIN.)", 332, 397, 4)]
    rule = (True, (650, 700, 400, []))

    def items(ws=words, vs=row, rules=(rule,)):
        return list(frame_dimensions._envelope(ws, vs, MM, rules))

    (item,) = items()
    assert item["raw"] == "5250 (MIN.)" and item["line_bbox"] == [400, 650, 400, 700]
    assert item["kind"] == "clearance" and item["rotate_ccw"] == 270
    assert not items(vs=row[:1])
    assert not items(ws=words[:2])
    assert not items(rules=[rule, rule])
    assert not items(rules=[(True, (650, 700, 421, []))])


def test_classify_a_plan_width_only_with_a_single_span_and_both_abutments():
    words = [centred("WA", 200, 210), centred("EA", 400, 210), centred("PLAN", 300, 605)]
    words += [centred("WING", x, y) for x in (130, 480) for y in (255, 505)]
    span = {"kind": "span", "label": "Clear span", "bbox": [295, 234, 305, 240]}
    width = {"kind": "unassigned", "line_bbox": [145, 270, 145, 453]}
    section_openings._plan_width(words[:-1], [span], [width])
    section_openings._plan_width(words, [span, span], [width])
    section_openings._plan_width(words, [span], [width, width])
    assert width["kind"] == "unassigned"
    section_openings._plan_width(words, [span], [width])
    assert width["kind"] == "width" and "approach" in width["context"]


def test_repeated_vertical_minima_need_printed_agreement_and_individual_arrows():
    caption = line("5.4m HEADROOM ENVELOPE", x=380, y=808)
    roads = [centred("CARRIAGEWAY", x, 830) for x in (180, 474)]
    vertical = [
        w for y in (190, 490) for w in (centred("5400", 181, y, 4), centred("min", 192, y, 4))
    ]
    arrows = [(True, (790, 840, x, [])) for x in (193, 493)]

    def read(label=caption, lines=arrows):
        return list(frame_dimensions._repeated_headroom(label + roads, vertical, MM, lines))

    found = read()
    assert len(found) == 2 and all(w["raw"] == "5400 min" for w in found)
    assert not read(lines=arrows[:1])
    assert not read(label=line("5.2m HEADROOM ENVELOPE", x=380, y=808))
    assert not read(label=caption * 2)


def test_symmetric_raised_verges_and_hard_strips_need_all_their_labels():
    ws = [centred("7300", 300, 225), centred("CARRIAGEWAY", 300, 234)]
    for x in (170, 430):
        ws.extend([centred("2200", x, 217), centred("RAISED", x, 225), centred("VERGE", x, 234)])
    for x in (220, 380):
        ws.extend([centred("1100", x, 221), centred("HARDSTRIP", x, 230)])
    result = figures(ws)
    assert sorted(z["value_mm"] for z in result) == ["1100", "1100", "2200", "2200"]
    assert not figures(ws[:-1])
    assert not figures([*ws[:-2], replace(ws[-2], text="1300"), ws[-1]])


def test_numbered_lane_widths_cannot_use_an_isolated_lane_or_slip_number():
    ws = [centred("CARRIAGEWAY", 270, 115)]
    for i, (label, value) in enumerate(
        [("VERGE", "2500"), ("LANE 1", "3650"), ("LANE 2", "3500"), ("SLIP 1", "4300")]
    ):
        x = 160 + i * 60
        ws.append(centred(value, x, 140))
        if i == 0:
            ws.append(centred(label, x, 149))
        else:
            text, num = label.split()
            ws.extend([centred(text, x - 2, 149), centred(num, x + 7, 149)])
    result = figures(ws)
    assert {v["value_mm"] for v in result} == {"2500", "3650", "3500", "4300"}
    assert not any("Lane" in v["label"] for v in figures(ws[1:]))
    assert not any("Slip" in v["label"] for v in figures(ws[-3:]))
