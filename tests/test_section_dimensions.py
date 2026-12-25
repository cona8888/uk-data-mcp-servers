"""Metric details require a local measurement label and a known printed unit."""

import pytest
from test_dimensions import Word, dim, line


def read(words):
    if isinstance(words, str):
        words = line(words)
    notes = dim.unit_notes(words, "layout")
    return list(dim.labelled(words, "layout", notes[0] if len(notes) == 1 else None))


def section(shift=0, *, units="metres"):
    return (
        line(f"All dimensions are in {units}", y=40)
        + [Word("3.65", x - 9, 200, x + 9, 209) for x in (140, 212)]
        + line("LANE 1", x=128)
        + line("LANE 2", x=200 + shift)
    )


def test_section_requires_two_distinct_lane_captions_and_a_general_note():
    words = section()
    first, second = read(list(reversed(words)))
    for n, item in enumerate((first, second), 1):
        assert item["value_mm"] == "3650" and item["unit_basis"] == "sheet_note"
        assert item["label"] == f"Lane {n} width" and item["unit_note"]["unit"] == "m"
        assert item["review_required"] and item["label_bbox"][1] > item["bbox"][1]
    assert first["bbox"] != second["bbox"]
    assert not read(section(14))
    assert not read(section(units="mm"))
    assert not read(section() + line("MIN", x=207, y=189))
    assert not read(section() + line("All dimensions in mm", y=60))
    assert not list(dim.labelled(words, "ocr", dim.unit_notes(words, "layout")[0]))


def test_adjacent_strip_is_kept_separate_from_variable_width():
    words = (
        section() + line("2.50", x=270, y=200) + line("HARD", x=270) + line("STRIP", x=268, y=226)
    )
    assert {r["label"] for r in read(words)} == {"Hard Strip width", "Lane 1 width", "Lane 2 width"}
    assert len(read(words + line("Varies", x=265, y=189))) == 2
    assert len(read(words + line("±", x=264, y=200))) == 2


def test_inline_sections_need_parallel_captioned_widths():
    left = line("2.00m Footway")
    assert not read(left)
    assert not read(left + line("6.30m Carriageway", x=210, y=250))
    assert [(r["kind"], r["value_mm"]) for r in read(left + line("6.30m Carriageway", x=210))] == [
        ("width", "2000"),
        ("width", "6300"),
    ]


def test_widths_below_stacked_captions_need_a_series():
    words = []
    for x, number in [(80, "1"), (135, "2")]:
        words += line("LANE", x=x, y=120) + line(number, x=x + 6, y=131)
        words += line("3.25m", x=x - 2, y=142)
    assert not read(words[:3])
    assert not read(words + line("MIN", x=135, y=154))
    assert [(v["value_mm"], v["unit_basis"]) for v in read(words)] == [("3250", "value")] * 2
    assert not list(dim.labelled(words, "ocr"))


def test_wrapped_general_note_needs_one_matching_line_and_no_conflict():
    intro = line("ALL DIMENSIONS ARE SHOWN IN", x=750, y=22)
    ending = line("METRES UNLESS SHOWN OTHERWISE.", x=750, y=33)
    words = line("LANE 1", x=110, y=140) + line("LANE 2", x=167, y=140)
    words += line("3.225", x=111, y=170) + line("3.500", x=168, y=170)
    assert not read(words + intro)
    assert not read(words + intro + line("METRES UNLESS SHOWN OTHERWISE.", x=500, y=33))
    assert not read(words + intro + ending + line("All dimensions in mm", y=60))
    first, second = read(words + intro + ending)
    assert first["unit_note"]["raw"] == "ALL DIMENSIONS ARE SHOWN IN METRES"
    assert first["unit_note"]["bbox"][3] > 33
    assert [first["value_mm"], second["value_mm"]] == ["3225", "3500"]


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        ("100mm thick concrete slab", "thickness", "100"),
        ("Wall (200 mm thick)", "thickness", "200"),
        ("120mm x 200mm x 300mm thick", "thickness", "300"),
        ("35 mm thick C20/25 concrete", "thickness", "35"),
        ("Base course 110mm AC32 HDM BASE", "thickness", "110"),
        ("50mm deep reinforced concrete slab", "depth", "50"),
        ("250mm wide band", "width", "250"),
        ("Via 110mm dia UPVC pipes with concrete protection", "diameter", "110"),
        ("2 no. 60mm layers of dense concrete", "thickness", "60"),
    ],
)
def test_dimension_is_a_single_observation_not_a_total(text, kind, value):
    [item] = read(text)
    assert (item["kind"], item["value_mm"]) == (kind, value)
    assert item["label_bbox"] and item["review_required"]


@pytest.mark.parametrize(
    "text",
    [
        "Tree Height 118.6m",
        "ZEV letter height 50mm",
        "Text height 10mm",
        "Canopy height 126m",
        "Minimum 100mm thick concrete slab",
        "75mm thick concrete slab ±10mm",
        "Up to 100mm of lean mix concrete",
        "Pipe diameter 450mm unless otherwise specified",
        "450mm dia pipe if approved",
        "115mm dia pipe to 220mm dia pipe",
        "New 100mm dia pipe or 150mm dia pipe",
        "Thickness 50mm if confirmed",
        "100mm centres",
        "30mm dia. sign",
        "Nominal 100mm wide strip",
        "Base course 10-20mm Type 1",
        "Type 1 to clause 803",
        "AC 32 HDM BASE 40/60",
        "250mm cover top",
    ],
)
def test_reject_levels_conditions_alternatives_and_material_names(text):
    assert not read(text)


def test_component_sequence_and_cover_must_align():
    start = line("Storage units 1.2m (L)")
    end = "x 0.50m (W) x 0.40m (D)"
    assert [(r["kind"], r["value_mm"]) for r in read(start + line(end, y=226))] == [
        ("length", "1200"),
        ("width", "500"),
        ("depth", "400"),
    ]
    assert not read(start + line(end, y=266))
    assert not read(start + line(end + " to 0.75m", y=226))
    assert not read(start + line(end.replace("0.50m", "500mm"), y=226))
    top = line("50mm cover top &")
    assert not read(top + line("65mm cover bottom", x=200, y=226))
    assert {r["value_mm"] for r in read(top + line("65mm cover bottom", y=226))} == {"50", "65"}
