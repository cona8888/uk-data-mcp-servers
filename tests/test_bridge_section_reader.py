"""Exercise synthetic sections separately from the public drawing references."""

from dataclasses import replace

import pytest
from test_bridge_fields import MM, centred
from test_dimensions import line

from uk_data_mcp.assurance import (
    cross_sections,
    deck_details,
    dimension_lines,
    frame_dimensions,
    recognition,
    sheet_reference,
)
from uk_data_mcp.assurance import dimensions as dim
from uk_data_mcp.assurance.title_block import Word, join


def test_chainage_and_dimension_note_requires_its_continuation():
    start = line("ALL DIMENSIONS & CHAINAGES ARE IN METRES UNLESS")
    end = line("STATED OTHERWISE.", y=227)
    assert dim.unit_notes(start + end, "layout")[0]["unit"] == "m"
    assert not dim.unit_notes(start, "layout")
    assert not dim.unit_notes(start + end, "ocr")
    assert not dim.unit_notes(start + line("STATED OTHERWISE", x=192, y=227), "layout")


def test_combined_metres_note_and_large_unsigned_sizes_prompt_a_check():
    words = line("ALL DIMENSIONS, CHAINAGES, LEVELS AND COORDINATES ARE IN METRES")
    words += line("18250", y=435)
    vertical = {270: line("5025 MIN CLEARANCE")}
    issues = []
    dim.check_large_sizes(words[:-1], vertical, issues)
    dim.check_large_sizes(words, None, issues)
    assert not issues
    dim.check_large_sizes(words, vertical, issues)
    assert issues == ["check_dimension_scale"]


def test_singular_note_is_a_full_phrase_in_layout_only():
    text = line("ALL DIMENSION ARE IN MILLIMETRES UNLESS NOTED OTHERWISE.")
    assert dim.unit_notes(text, "layout")[0]["unit"] == "mm"
    assert not dim.unit_notes(text[:-1], "layout")
    assert not dim.unit_notes(text, "ocr")


@pytest.mark.parametrize("alt", ["2.400", "2.401"])
def test_outer_margin_cross_check_does_not_invent_a_total(alt):
    words = [centred("2.000", 155, 150), centred("0.200", 122, 150), centred("0.200", 188, 150)]
    note = {**MM, "unit": "m"}
    assert not list(cross_sections._metric_bridges(words, note))
    result = list(cross_sections._metric_bridges(words + [centred(alt, 155, 141)], note))
    assert [v["value_mm"] for v in result] == (["2400", "2000"] if alt == "2.400" else [])


def test_staggered_strips_need_the_two_labels():
    numbers = [centred("1100", x, 205) for x in (160, 180)]
    labels = [centred("CARRIAGEWAY", 170, 194)]
    for x in (160, 180):
        labels.extend([centred("HARD", x, 212), centred("STRIP", x, 220)])
    found = list(cross_sections._symmetric_strips(numbers + labels, numbers, MM))
    assert len(found) == 2 and all(v["value_mm"] == "1100" for v in found)
    assert not list(cross_sections._symmetric_strips(numbers + labels[:-1], numbers, MM))


def deck(total):
    words = [centred(total, 330, 102)]
    for x in (240, 420):
        words.extend([centred("PARAPET", x - 22, 114), centred("PLINTH", x, 114)])
    for x, s in zip(range(240, 421, 30), "500 2000 3000 3100 2000 1000 500".split()):
        words.append(centred(s, x, 121))
    for x, s in zip(
        range(240, 421, 30), "VERGE LANE CARRIAGEWAY CARRIAGEWAY STRIP SHOULDER VERGE".split()
    ):
        words.append(centred(s, x, 134))
    return words


def test_printed_near_miss_keeps_discrepancy():
    good = list(deck_details._chain(deck("12100"), MM))
    assert good[0]["label"] == "Overall deck width (checked printed sum)"
    diff = list(deck_details._chain(deck("12200"), MM))
    assert diff[0]["value_mm"] == "12200" and "100 mm" in diff[0]["context"]
    assert all("sum differs" in v["label"] and v["review_required"] for v in diff)
    assert not list(deck_details._chain(deck("16000"), MM))
    assert not list(deck_details._chain(deck("12200")[:-1], MM))


def test_adjacent_disputed_dimensional_units_do_not_change_other_labels():
    words = line("ALL DIMENSIONS IN MILLIMETRES") + line("ALL DIMENSIONS IN METRES", y=240)
    issues = []
    result = recognition._dimensions(None, words + deck("12100"), None, issues)
    assert "check_dimension_units" in issues
    assert not any(v["unit_basis"] == "sheet_note" for v in result)


def test_metres_in_title_apply_only_to_both_identical_labelled_values():
    # The title type is smaller than the two sizes and sits beside the phrase.
    caption = line("9.2m x 4m TIMBER BRIDGE", x=735, y=849, height=8)
    head = Word("STRUCTURE", 700, 851.5, 730, 854.5)
    clear = line("CLEAR WIDTH", x=230, y=450, height=6)
    words = [
        head,
        *caption,
        *clear,
        centred("4000", join(clear).cx, 444),
        *line("9200 OVERALL BRIDGE LENGTH"),
    ]
    values = deck_details.paired_title(words)
    assert [(v["kind"], v["value_mm"]) for v in values] == [("length", "9200"), ("width", "4000")]
    assert all(v["unit_basis"] == "title_pair" and v["unit_note"]["unit"] == "m" for v in values)
    for key in ("9200", "4000", "CLEAR", "STRUCTURE"):
        assert not deck_details.paired_title([w for w in words if w.text != key])
    assert not deck_details.paired_title(
        [replace(w, text="4090") if w.text == "4000" else w for w in words]
    )


def test_plan_length_requires_both_rules_and_matching_minimum_widths(monkeypatch):
    words = line("9400 x 4200mm Footbridge", y=85) + [
        centred("9.4m", 480, 668),
        centred("9.4m", 478, 770),
    ]
    widths = [{"label": "Minimum internal bridge width", "value_mm": "4200"}] * 2

    def actual(lines):
        calls = iter(lines)
        monkeypatch.setattr(deck_details, "_plan_rule", lambda *args: next(calls))
        return list(deck_details.paired_plan(None, words, widths))

    a, b = [430, 661, 530, 675], [428, 763, 528, 777]
    assert len(actual([a, b])) == 2
    assert not actual([a, None])
    assert not actual([a, [430, 770, 530, 765]])
    widths[1] = {**widths[1], "value_mm": "4250"}
    assert not actual([])


def test_extension_must_touch_arrow_tip_and_preserve_its_axis():
    leader = [(92, 240), (110, 240)]
    shaft = [(114, 240), (136, 240)]
    left = [(114, 239), (114, 241), (110, 240)]
    right = [(136, 239), (136, 241), (140, 240)]
    assert dimension_lines._extended([shaft, leader, left, right], 1) == (92, 110, 140, 240)
    assert not dimension_lines._extended([shaft, [(89, 240), (108, 240)], left, right], 1)
    assert not dimension_lines._extended([shaft, leader, left, left], 1)


def test_rail_minimum_requires_named_rail_and_a_single_leader():
    row = line("7200 min", x=120, y=614, height=6)
    labels = line("WEST MAINLINE", x=578, y=913, height=6)
    candidates = [(846, 884, 907, 621)]

    def result(v=row, labels=labels, arrows=candidates):
        return list(frame_dimensions.rail_minimum(labels, v, MM, arrows))

    (item,) = result()
    assert (item["raw"], item["rotate_ccw"], item["line_bbox"]) == (
        "7200 min",
        270,
        [621, 884, 621, 907],
    )
    assert not result(row[:1])
    assert not result(labels=labels[:-1])
    assert not result(arrows=candidates * 2)


def test_component_footer_must_repeat_the_whole_serial():
    upper = [
        centred(s, x, 850, 4) for s, x in zip(("HEPIN", "ORIGINATOR", "VOLUME"), (715, 780, 824))
    ]
    first = [centred(s, x, 858) for s, x in zip(("HE999999", "ABC", "012"), (715, 780, 824))]
    last = [centred(s, x, 869) for s, x in zip(("ZA01", "DR", "X", "00132"), (720, 760, 790, 825))]
    lower = [
        centred(s, x, 876, 4)
        for s, x in zip(
            ("SECTION", "DIRECTION", "TYPE", "ROLE", "NUMBER"), (697, 731, 760, 790, 825)
        )
    ]
    code = join(first + last, "-").text
    footer = Word(code, first[0].left, 881, 872, 888)
    rows = upper + first + last + lower
    (found,) = list(sheet_reference._native_tables(rows + [footer]))
    assert found["value"] == code and "checked" in found["label"]
    assert not list(sheet_reference._native_tables(rows + [replace(footer, text=code[:-1] + "8")]))
    assert not list(sheet_reference._native_tables(rows + [footer, footer]))
    assert not list(sheet_reference._native_tables(rows[2:] + [footer]))


def test_bilingual_heading_needs_corroborating_job_and_matching_issue():
    heading = line("Rhif y Llun Dwg No. Adolygiad Revision", x=706, y=864, height=6)
    job = line("P1284", x=706, y=852, height=6)
    number = line("P1284-C23-124", x=706, y=875, height=6)
    rev = line("B04", x=heading[-2].left, y=875, height=6)
    words = heading + number + rev

    def read(ws, prior=()):
        return [v["value"] for v in sheet_reference.missing_fields(ws, [], 1, prior)]

    assert read(words + job) == ["P1284-C23-124", "B04"]
    assert not read(words)
    assert not read(words + job, [{"key": "revision", "value": "B05"}])
    assert not read(words + job, [{"key": "drawing_id", "value": "OTHER"}])
