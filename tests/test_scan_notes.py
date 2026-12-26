"""Isolated regression cases for mixed-contrast issue boxes and engineering notes."""

from dataclasses import replace

import pytest
from PIL import Image, ImageDraw
from test_dimensions import Word, line
from test_section_dimensions import read

from uk_data_mcp.assurance import boxed_stamps, printed_codes, scan_notes


def _issue(first="DRAWING ISSUED", second="FOR AS BUILT", tail=None):
    words = line(first, y=115, score=77) + line(second, y=130, score=96)
    if tail:
        words += line(tail, y=146, score=90)
    return words


def test_pale_issue_caption_keeps_only_the_literal_purpose_and_its_score():
    words = _issue(tail="DATE: 3rd April 1996")
    assert boxed_stamps._read(words) == ("FOR AS BUILT", 96)
    assert boxed_stamps._read(words[:-1]) is None
    assert boxed_stamps._read(_issue()) == ("FOR AS BUILT", 96)
    words[2] = replace(words[2], confidence=47)
    assert boxed_stamps._read(words) is None


@pytest.mark.parametrize(
    "words",
    [
        _issue("DRAWING REQUESTED"),
        _issue("DRAWING NOT ISSUED"),
        _issue(second="FOR AS-BUILT APPROVAL"),
        _issue(second="☐ FOR AS BUILT"),
        _issue(tail="NOT FOR CONSTRUCTION"),
        _issue(tail="DATE: NOT ISSUED YET"),
        _issue(second="AS BUILT"),
    ],
)
def test_other_box_contents_do_not_fit_the_issue_template(words):
    assert boxed_stamps._read(words) is None


def _title(value="3615/T/RD03", rev="B"):
    return (
        line("DRAWING No.:", x=868, y=860, score=94)
        + line("REV:", x=952, y=860, score=96)
        + line(value, x=870, y=875, score=88)
        + line(rev, x=956, y=875, score=96)
    )


def test_faint_heading_needs_aligned_fields_and_independent_repeats():
    a = _title()
    assert printed_codes.faded_locator(a)
    assert [h["value"] for h in printed_codes.faded_title(a, a)] == ["3615/T/RD03", "B"]
    assert [h["value"] for h in printed_codes.faded_title(a, _title(rev="C"))] == ["3615/T/RD03"]
    assert [h["value"] for h in printed_codes.faded_title(a, _title("3615/T/RD08"))] == ["B"]
    for code in ("3615/T/RDO3", "3615/T/RDI3"):
        assert [h["value"] for h in printed_codes.faded_title(_title(code), _title(code))] == ["B"]
    assert not printed_codes.faded_title(a, a[1:])
    assert not printed_codes.faded_title(a, a + line("C", x=980, y=875, score=87))
    assert not printed_codes.faded_title(a, _title(rev="I"))
    assert not printed_codes.faded_locator(a + a)


def _ring(diagonal):
    im = Image.new("L", (136, 40), 255)
    pen = ImageDraw.Draw(im)
    pen.ellipse((2, 2, 30, 37), width=4, outline=0)
    if diagonal:
        pen.line((4, 36, 27, 3), width=4, fill=0)
    pen.rectangle((38, 2, 45, 37), fill=0)
    return im


def test_suffix_requires_a_separate_slashed_ring_and_a_matching_read():
    assert scan_notes._after_symbol(_ring(False)) is None
    assert scan_notes._after_symbol(Image.new("L", (210, 32), 255)) is None
    tile = Image.new("L", (220, 80), 255)
    tile.paste(_ring(True), (0, 0))
    a = Word("2160mm", 2, 2, 134, 38, 17)

    def recheck(output, score=95):
        return scan_notes._suffix(tile, (0, 0, 220, 80), a, lambda *args: line(output, score=score))

    assert recheck("160mm").text == "Ø160mm"
    assert recheck("160mm", 56) is None
    assert recheck("160") is None
    assert recheck("180mm") is None
    assert recheck("160mm min.") is None
    ImageDraw.Draw(tile).line((22, 19, 43, 19), fill=0, width=4)
    assert recheck("160mm") is None


def test_known_detail_requires_two_scales_and_the_continuation():
    loc = line("mm deep", score=64)
    row = line("330 mm deep RC", score=94)
    note = row + line("base slab", y=230, score=95)

    def confirm(second):
        samples = iter((note, second))
        return list(
            scan_notes.confirmed(loc, lambda *_: None, lambda *_: next(samples), lambda im: im)
        )

    [item] = confirm(note)
    assert (item["kind"], item["value_mm"], item["method"]) == ("depth", "330", "ocr")
    assert item["label"] == "RC base slab" and item["review_required"]
    assert not confirm(row)
    assert not confirm([replace(note[0], text="380"), *note[1:]])
    assert not confirm(note + line("minimum", y=230, x=126, score=91))


@pytest.mark.parametrize("qualifier", ["MIN", "MAX", "VARIES", "NOMINAL"])
def test_no_unqualified_pipe_label_in_presence_of_constraints(qualifier):
    first = line("2160mm", x=175, y=190, score=88)
    second = line("Ventilation Pipe", x=166, y=208, score=92)
    assert scan_notes._pipe_label(first[0], first, first + second)
    assert not scan_notes._pipe_label(
        first[0], first, first + second + line(qualifier, x=180, y=222, score=87)
    )


def test_long_section_does_not_apply_one_unit_across_a_row():
    captions = line("Name", y=120) + line("Cover and Invert", y=170) + line("Pipe Length", y=195)
    label = line("Pipe Dia.", y=148)
    numbers = line("150mm", x=194, y=148) + line("225mm", x=417, y=148)
    assert [v["value_mm"] for v in read(captions + label + numbers)] == ["150", "225"]
    assert not read(label + numbers)
    assert not read(captions + label + numbers[:1] + line("225", x=417, y=148))
    assert not read(captions + label + numbers + line("MIN", x=470, y=148))


def test_topsoil_applicability_survives_wrapping_and_rejects_unknown_conditions():
    caption = line("Topsoil in areas where turfed or seeded")
    rest = line("with wild flowers.")
    assert scan_notes._planting(caption, rest) == (
        "Topsoil in areas where turfed or seeded with wild flowers",
        rest,
    )
    assert not scan_notes._planting(caption, [])
    assert not scan_notes._planting(caption, line("except around cables."))
    assert not scan_notes._planting(caption, line("with 5 mm stones."))


def test_wrapped_qualification_above_typed_dimension_is_preserved_by_abstaining():
    rows = [
        line("Minimum", y=198, score=91),
        line("330 mm deep RC", score=94),
        line("base slab", y=230, score=95),
    ]
    assert not scan_notes._layer(rows, rows[1])


def test_bridge_pairs_require_the_printed_unit_note_and_a_clear_neighbourhood():
    unit = line("All dimensions are in millimetres", y=44)
    words = line("3490 BETWEEN", x=80, y=172) + line("PARAPET RAILS", x=78, y=185)
    [item] = read(unit + words)
    assert item["kind"] == "width" and item["value_mm"] == "3490"
    assert not read(words)
    assert not read(unit + line("Minimum", x=80, y=161) + words)
    [item] = read(unit + line("1720", x=108, y=173) + line("Clearance", x=98, y=185))
    assert item["kind"] == "clearance" and item["unit_basis"] == "sheet_note"
